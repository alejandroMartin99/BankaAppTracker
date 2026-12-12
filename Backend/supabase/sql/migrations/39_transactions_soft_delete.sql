-- Borrado lógico de transacciones + saldo actual por cuenta.
-- Las filas borradas se conservan (deleted_at) para que la reimportación no las vuelva a insertar:
-- la deduplicación por transaction_id las sigue viendo.
-- Ejecutar en Supabase → SQL Editor ANTES de desplegar el backend.

ALTER TABLE public.transactions ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_transactions_active
  ON public.transactions (account_id, dt_date DESC)
  WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_transactions_deleted
  ON public.transactions (account_id, deleted_at DESC)
  WHERE deleted_at IS NOT NULL;

-- copy_public_transactions_to_recovery hace INSERT ... SELECT *: ambas tablas deben tener las mismas columnas.
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM information_schema.tables
    WHERE table_schema = 'recovery' AND table_name = 'transactions'
  ) THEN
    ALTER TABLE recovery.transactions ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
  END IF;
END $$;

DROP POLICY IF EXISTS "transactions_select_linked" ON public.transactions;
CREATE POLICY "transactions_select_linked"
  ON public.transactions
  FOR SELECT
  TO authenticated
  USING (
    deleted_at IS NULL
    AND account_id IN (
      SELECT ua.account_id
      FROM public.user_accounts ua
      WHERE ua.user_id = auth.uid()
    )
  );

-- Último saldo de cada cuenta (solo movimientos activos), sin límite global de filas.
CREATE OR REPLACE FUNCTION public.latest_balance_per_account(account_ids UUID[])
RETURNS TABLE (account_id UUID, saldo NUMERIC, dt_date TIMESTAMPTZ)
LANGUAGE sql
STABLE
SET search_path = public
AS $$
  SELECT DISTINCT ON (t.account_id) t.account_id, t.saldo, t.dt_date
  FROM public.transactions t
  WHERE t.account_id = ANY(account_ids)
    AND t.deleted_at IS NULL
    AND t.saldo IS NOT NULL
  ORDER BY t.account_id, t.dt_date DESC, t.id DESC;
$$;

REVOKE ALL ON FUNCTION public.latest_balance_per_account(UUID[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.latest_balance_per_account(UUID[]) TO service_role;
