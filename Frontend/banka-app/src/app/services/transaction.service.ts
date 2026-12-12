import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { forkJoin, Observable, Subject, of } from 'rxjs';
import { concatMap, finalize, map, shareReplay, tap } from 'rxjs/operators';
import {
  Transaction,
  TransactionResponse,
  TransactionQueryParams,
  BalancesResponse,
  AccountsResponse,
} from '../models/transaction.model';
import { environment } from '../../environment';
import { isOtherCategory } from '../utils/category-utils';

/** TTL caché en memoria de GET transactions y GET balances (ms); invalidación vía `dataRefresh$` y logout. */
const TRANSACTIONS_CACHE_TTL_MS = 15 * 60 * 1000;

/** Respuesta de GET /GET/category-catalog (transacciones del usuario en BD + reglas del importador). */
export interface CategoryCatalogResponse {
  success: boolean;
  categories: string[];
  subcategories_by_category: Record<string, string[]>;
}

export interface SharedPartnerInfo {
  user_id: string;
  display_name: string;
  account_names: string[];
}

export interface SharedTransactionsResponse extends TransactionResponse {
  shared_with_user_name?: string | null;
  shared_balances_enabled?: boolean;
  partners?: SharedPartnerInfo[];
  partner_accounts_linked?: boolean;
  joint_account_names?: string[];
}

export interface MortgageSettings {
  principal: number;
  annual_rate: number;
  term_years: number;
}

export interface MortgageReceiptState {
  transaction_id: number;
  confirmed: boolean;
  included_in_calculation: boolean;
}

export interface MortgageConfigResponse {
  success: boolean;
  settings: MortgageSettings;
  receipts: MortgageReceiptState[];
}

export interface UploadResponse {
  success: boolean;
  filename?: string;
  /** Tipo de extracto detectado: 'Revolut' | 'Ibercaja' */
  source_type?: string;
  summary?: {
    total_received: number;
    total_inserted: number;
    total_duplicates: number;
  };
}

@Injectable({
  providedIn: 'root'
})
export class TransactionService {
  private apiUrl = environment.apiUrl;
  private transactionsUrl = `${this.apiUrl}/GET/transactions`;
  private sharedTransactionsUrl = `${this.apiUrl}/GET/shared-transactions`;
  private categoryCatalogUrl = `${this.apiUrl}/GET/category-catalog`;
  private mortgageUrl = `${this.apiUrl}/GET/mortgage`;
  private balancesUrl = `${this.apiUrl}/GET/balances`;
   private accountsUrl = `${this.apiUrl}/GET/accounts`;
  private uploadUrl = `${this.apiUrl}/upload/Transactions`;

  /**
   * Avisa a las pantallas de que recalculen. No vacía la caché: quien invalida datos del servidor
   * usa `notifyDataChanged()`; las mutaciones locales parchean el snapshot y luego emiten.
   */
  readonly dataRefresh$ = new Subject<void>();

  /**
   * Snapshot completo del GET /transactions (sin filtros; solo activas, sin papelera).
   * Filtros por fecha y paginación se aplican en cliente sobre esta copia.
   */
  private transactionsSnapshot: { body: TransactionResponse; storedAt: number } | null = null;

  /** Snapshot de GET /balances (saldos por cuenta mostrados en Gastos). */
  private balancesSnapshot: { body: BalancesResponse; storedAt: number } | null = null;

  /** Evita peticiones duplicadas al cargar el snapshot completo. */
  private inflightTransactions$: Observable<TransactionResponse> | null = null;

  constructor(private http: HttpClient) {}

  /** Vacía caché de transacciones y saldos (logout, invalidación explícita). */
  clearTransactionsCache(): void {
    this.transactionsSnapshot = null;
    this.balancesSnapshot = null;
    this.inflightTransactions$ = null;
  }

  /** True si ya hay snapshot de transacciones en memoria (TTL válido). */
  hasTransactionsCache(): boolean {
    const snap = this.transactionsSnapshot;
    if (!snap) return false;
    return Date.now() - snap.storedAt < TRANSACTIONS_CACHE_TTL_MS;
  }

  /** Precarga inicial compartida por Gastos, Resumen, Charts… */
  prefetchInitialData(): Observable<TransactionResponse> {
    return this.ensureFullTransactionsSnapshot();
  }

  /** Tras mutaciones (upload, edición masiva): limpia caché y avisa a las pantallas. */
  notifyDataChanged(): void {
    this.clearTransactionsCache();
    this.dataRefresh$.next();
  }

  /** Quita filas del snapshot sin volver a descargarlo; los saldos sí se recargan. */
  private removeFromSnapshot(ids: number[]): void {
    this.balancesSnapshot = null;
    const snap = this.transactionsSnapshot;
    if (!snap || !ids.length) return;
    const gone = new Set(ids);
    const rows = (snap.body.data || []).filter((t) => t.id == null || !gone.has(t.id));
    snap.body = { ...snap.body, data: rows, count: rows.length };
  }

  private patchSnapshot(ids: number[], patch: Partial<Transaction>): void {
    const snap = this.transactionsSnapshot;
    if (!snap || !ids.length) return;
    const targets = new Set(ids);
    const rows = (snap.body.data || []).map((t) => (t.id != null && targets.has(t.id) ? { ...t, ...patch } : t));
    if ('dt_date' in patch) {
      rows.sort((a, b) => (b.dt_date || '').localeCompare(a.dt_date || ''));
    }
    if ('importe' in patch || 'dt_date' in patch) {
      this.balancesSnapshot = null;
    }
    snap.body = { ...snap.body, data: rows };
  }

  private cloneTransactionResponse(r: TransactionResponse): TransactionResponse {
    return structuredClone(r);
  }

  private cloneBalancesResponse(r: BalancesResponse): BalancesResponse {
    return structuredClone(r);
  }

  private txDay(dt: string | undefined | null): string {
    const s = (dt ?? '').toString().trim();
    if (!s) return '';
    return s.length >= 10 ? s.slice(0, 10) : s;
  }

  private rowInDateRange(row: Transaction, from?: string, to?: string): boolean {
    const d = this.txDay(row.dt_date ?? (row as { transaction_date?: string }).transaction_date);
    if (!d) return false;
    if (from && d < from) return false;
    if (to && d > to) return false;
    return true;
  }

  /**
   * Aplica from/to, luego limit/offset sobre el snapshot ya ordenado (desc. como el API).
   */
  private applyFiltersOnSnapshot(
    fullResponse: TransactionResponse,
    params?: TransactionQueryParams,
  ): TransactionResponse {
    const rows = Array.isArray(fullResponse.data) ? fullResponse.data : [];
    const from = params?.from_date?.trim();
    const to = params?.to_date?.trim();
    const filtered =
      from || to ? rows.filter((r) => this.rowInDateRange(r as Transaction, from, to)) : [...rows];
    const total = filtered.length;
    const limit = params?.limit;
    const offset = params?.offset ?? 0;
    let page = filtered;
    if (limit != null && limit > 0) {
      page = filtered.slice(offset, offset + limit);
    } else if (offset > 0) {
      page = filtered.slice(offset);
    }
    const out: TransactionResponse = {
      success: fullResponse.success,
      count: total,
      data: page,
    };
    if (params?.limit != null) out.limit = params.limit;
    if (params?.offset !== undefined) out.offset = params.offset;
    return out;
  }

  private fetchTransactionsPage(page: number, pageSize: number): Observable<TransactionResponse> {
    const params = new HttpParams()
      .set('page', String(page))
      .set('page_size', String(pageSize));
    return this.http.get<TransactionResponse>(this.transactionsUrl, { params });
  }

  /** Carga todas las páginas del backend (page_size=1000) para el snapshot en cliente. */
  private loadAllTransactionsFromApi(): Observable<TransactionResponse> {
    const pageSize = 1000;
    return this.fetchTransactionsPage(1, pageSize).pipe(
      concatMap((first) => {
        const firstRows = Array.isArray(first.data) ? first.data : [];
        const total = first.count ?? firstRows.length;
        const pages = Math.max(1, Math.ceil(total / pageSize));
        if (pages <= 1) {
          return of({ ...first, count: total, data: firstRows });
        }
        const restPages = Array.from({ length: pages - 1 }, (_, i) =>
          this.fetchTransactionsPage(i + 2, pageSize),
        );
        return forkJoin(restPages).pipe(
          map((responses) => {
            const allRows = [...firstRows];
            for (const r of responses) {
              if (Array.isArray(r.data)) allRows.push(...r.data);
            }
            return { ...first, success: first.success, count: total, data: allRows };
          }),
        );
      }),
      tap((body) => {
        this.transactionsSnapshot = {
          body: this.cloneTransactionResponse(body),
          storedAt: Date.now(),
        };
      }),
    );
  }

  private ensureFullTransactionsSnapshot(): Observable<TransactionResponse> {
    const now = Date.now();
    if (
      this.transactionsSnapshot &&
      now - this.transactionsSnapshot.storedAt < TRANSACTIONS_CACHE_TTL_MS
    ) {
      return of(this.cloneTransactionResponse(this.transactionsSnapshot.body));
    }
    if (!this.inflightTransactions$) {
      this.inflightTransactions$ = this.loadAllTransactionsFromApi().pipe(
        shareReplay(1),
        finalize(() => {
          this.inflightTransactions$ = null;
        }),
      );
    }
    return this.inflightTransactions$.pipe(
      map((body) => this.cloneTransactionResponse(body)),
    );
  }

  /** Cuenta movimientos con categoría Otro/Otros (snapshot completo en cliente). */
  countOtherCategoryTransactions(): Observable<number> {
    return this.ensureFullTransactionsSnapshot().pipe(
      map((res) => {
        const rows = Array.isArray(res.data) ? res.data : [];
        return rows.filter((t) => isOtherCategory(t.categoria)).length;
      }),
    );
  }

  /**
   * Sube archivo de extracto (Excel o CSV) para importar transacciones
   */
  uploadTransactions(file: File): Observable<UploadResponse> {
    const formData = new FormData();
    formData.append('file', file);
    return this.http.post<UploadResponse>(this.uploadUrl, formData).pipe(
      tap((res) => {
        if (res?.success !== false) {
          this.notifyDataChanged();
        }
      }),
    );
  }

  getBalances(): Observable<BalancesResponse> {
    const now = Date.now();
    if (
      this.balancesSnapshot &&
      now - this.balancesSnapshot.storedAt < TRANSACTIONS_CACHE_TTL_MS
    ) {
      return of(this.cloneBalancesResponse(this.balancesSnapshot.body));
    }
    return this.http.get<BalancesResponse>(this.balancesUrl).pipe(
      tap((body) => {
        this.balancesSnapshot = {
          body: this.cloneBalancesResponse(body),
          storedAt: Date.now(),
        };
      }),
    );
  }

  /**
   * Catálogo para desplegables: valores distintos en tus transacciones (Supabase) unidos a las reglas del importador.
   */
  getCategoryCatalog(): Observable<CategoryCatalogResponse> {
    return this.http.get<CategoryCatalogResponse>(this.categoryCatalogUrl);
  }

  /**
   * Obtiene las cuentas vinculadas al usuario actual.
   */
  getAccounts(): Observable<AccountsResponse> {
    return this.http.get<AccountsResponse>(this.accountsUrl);
  }

  /**
   * Snapshot completo paginado en servidor (page_size=1000), caché TTL; filtros limit/offset en cliente.
   */
  getTransactions(params?: TransactionQueryParams): Observable<TransactionResponse> {
    return this.ensureFullTransactionsSnapshot().pipe(
      map((full) => this.applyFiltersOnSnapshot(full, params)),
    );
  }

  /**
   * Obtiene transacciones por rango de fechas
   */
  getTransactionsByDateRange(fromDate: string, toDate: string, limit: number = 50): Observable<TransactionResponse> {
    return this.getTransactions({
      from_date: fromDate,
      to_date: toDate,
      limit: limit,
      offset: 0
    });
  }

  /**
   * Obtiene transacciones con paginación
   */
  getTransactionsPaginated(page: number, pageSize: number = 50): Observable<TransactionResponse> {
    const offset = (page - 1) * pageSize;
    return this.getTransactions({
      limit: pageSize,
      offset: offset
    });
  }

  /**
   * Transacciones para gastos compartidos (propias + pareja vinculada por Conjunta + shares explícitos).
   * Carga todas las páginas del backend.
   */
  getSharedTransactions(params?: { from_date?: string; to_date?: string }): Observable<SharedTransactionsResponse> {
    const pageSize = 1000;
    let httpParams = new HttpParams().set('page', '1').set('page_size', String(pageSize));
    if (params?.from_date) httpParams = httpParams.set('from_date', params.from_date);
    if (params?.to_date) httpParams = httpParams.set('to_date', params.to_date);
    return this.http.get<SharedTransactionsResponse>(this.sharedTransactionsUrl, { params: httpParams }).pipe(
      concatMap((first) => {
        const firstRows = Array.isArray(first.data) ? first.data : [];
        const total = first.count ?? firstRows.length;
        const pages = Math.max(1, Math.ceil(total / pageSize));
        if (pages <= 1) {
          return of({ ...first, count: total, data: firstRows });
        }
        const restPages = Array.from({ length: pages - 1 }, (_, i) => {
          let p = new HttpParams()
            .set('page', String(i + 2))
            .set('page_size', String(pageSize));
          if (params?.from_date) p = p.set('from_date', params.from_date);
          if (params?.to_date) p = p.set('to_date', params.to_date);
          return this.http.get<SharedTransactionsResponse>(this.sharedTransactionsUrl, { params: p });
        });
        return forkJoin(restPages).pipe(
          map((responses) => {
            const allRows = [...firstRows];
            for (const r of responses) {
              if (Array.isArray(r.data)) allRows.push(...r.data);
            }
            return { ...first, count: total, data: allRows };
          }),
        );
      }),
    );
  }

  /** Activa/desactiva la inclusión de saldos de usuarios vinculados en Compartidos. */
  updateSharedConsent(enabled: boolean): Observable<{ success: boolean; shared_balances_enabled: boolean }> {
    return this.http.patch<{ success: boolean; shared_balances_enabled: boolean }>(
      `${this.apiUrl}/GET/shared-consent`,
      { enabled }
    );
  }

  getMortgageConfig(): Observable<MortgageConfigResponse> {
    return this.http.get<MortgageConfigResponse>(this.mortgageUrl);
  }

  updateMortgageSettings(payload: MortgageSettings): Observable<{ success: boolean; settings: MortgageSettings }> {
    return this.http.patch<{ success: boolean; settings: MortgageSettings }>(
      `${this.mortgageUrl}/settings`,
      payload
    );
  }

  updateMortgageReceipt(payload: MortgageReceiptState): Observable<{ success: boolean }> {
    return this.http.patch<{ success: boolean }>(
      `${this.mortgageUrl}/receipts`,
      payload
    );
  }

  /**
   * Actualiza categoría y subcategoría de una transacción existente (por id de fila).
   */
  updateTransactionCategory(id: number, categoria: string | null, subcategoria: string | null): Observable<{ success: boolean; updated: number }> {
    return this.http
      .patch<{ success: boolean; updated: number }>(`${this.transactionsUrl}/${id}/category`, { categoria, subcategoria })
      .pipe(
        tap(() => {
          this.patchSnapshot([id], { categoria: categoria ?? '', subcategoria: subcategoria ?? '' });
          this.dataRefresh$.next();
        }),
      );
  }

  /**
   * Actualiza detalles de una transacción (fecha, descripción, importe). Solo se envían los campos presentes.
   */
  updateTransactionDetails(
    id: number,
    details: { dt_date?: string; descripcion?: string; importe?: number }
  ): Observable<{ success: boolean; updated: number }> {
    return this.http.patch<{ success: boolean; updated: number }>(`${this.transactionsUrl}/${id}`, details).pipe(
      tap(() => {
        this.patchSnapshot([id], details);
        this.dataRefresh$.next();
      }),
    );
  }

  /** Mueve una transacción a la papelera (no se reimporta al volver a subir el extracto). */
  deleteTransaction(id: number): Observable<{ success: boolean; deleted: number }> {
    return this.http.delete<{ success: boolean; deleted: number }>(`${this.transactionsUrl}/${id}`).pipe(
      tap(() => {
        this.removeFromSnapshot([id]);
        this.dataRefresh$.next();
      }),
    );
  }

  /** Mueve varias transacciones a la papelera en una sola petición. */
  deleteTransactionsBatch(ids: number[]): Observable<{ success: boolean; deleted: number; deleted_ids: number[] }> {
    return this.http
      .post<{ success: boolean; deleted: number; deleted_ids: number[] }>(`${this.transactionsUrl}/batch-delete`, { ids })
      .pipe(
        tap((res) => {
          const deleted = res.deleted_ids || [];
          if (!deleted.length) return;
          this.removeFromSnapshot(deleted);
          this.dataRefresh$.next();
        }),
      );
  }

  /** Aplica la misma categoría/subcategoría a varias filas en una sola petición. */
  updateTransactionsCategoryBatch(
    ids: number[],
    categoria: string | null,
    subcategoria: string | null
  ): Observable<{ success: boolean; updated: number; updated_ids: number[] }> {
    return this.http
      .post<{ success: boolean; updated: number; updated_ids: number[] }>(`${this.transactionsUrl}/batch-category`, {
        ids,
        categoria,
        subcategoria,
      })
      .pipe(
        tap((res) => {
          const updated = res.updated_ids || [];
          if (!updated.length) return;
          this.patchSnapshot(updated, { categoria: categoria ?? '', subcategoria: subcategoria ?? '' });
          this.dataRefresh$.next();
        }),
      );
  }

  getDeletedTransactions(): Observable<TransactionResponse> {
    const params = new HttpParams().set('page', '1').set('page_size', '1000');
    return this.http.get<TransactionResponse>(`${this.transactionsUrl}/deleted`, { params });
  }

  /** Saca filas de la papelera; vuelven a gráficos y resúmenes (se recarga el snapshot). */
  restoreTransactions(ids: number[]): Observable<{ success: boolean; restored: number; restored_ids: number[] }> {
    return this.http
      .post<{ success: boolean; restored: number; restored_ids: number[] }>(`${this.transactionsUrl}/restore`, { ids })
      .pipe(
        tap((res) => {
          if ((res.restored_ids || []).length) this.notifyDataChanged();
        }),
      );
  }

  /** Borrado definitivo de filas de la papelera: una nueva importación del extracto volvería a traerlas. */
  purgeTransactions(ids: number[]): Observable<{ success: boolean; purged: number; purged_ids: number[] }> {
    return this.http.post<{ success: boolean; purged: number; purged_ids: number[] }>(`${this.transactionsUrl}/purge`, {
      ids,
    });
  }

  /**
   * Actualiza el nombre visible de una cuenta.
   */
  updateAccountName(accountId: string, displayName: string): Observable<{ success: boolean; updated: number; display_name: string }> {
    return this.http.patch<{ success: boolean; updated: number; display_name: string }>(
      `${this.accountsUrl}/${accountId}`,
      { display_name: displayName }
    );
  }
}