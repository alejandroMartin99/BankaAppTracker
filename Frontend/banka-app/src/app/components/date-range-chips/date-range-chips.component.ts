import { Component, EventEmitter, Input, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { DialogDirective } from '../../directives/dialog.directive';

export type DatePreset = 'all' | 'month' | '30d' | '3m' | 'year' | 'custom';

export interface DateRangeChange {
  preset: DatePreset;
  from: string;
  to: string;
}

export function rangeForPreset(preset: DatePreset, now = new Date()): { from: string; to: string } {
  const iso = (d: Date) => d.toISOString().slice(0, 10);
  const to = iso(now);
  if (preset === 'all' || preset === 'custom') return { from: '', to: '' };
  if (preset === 'month') {
    return { from: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`, to };
  }
  if (preset === '30d') {
    const d = new Date(now);
    d.setDate(d.getDate() - 30);
    return { from: iso(d), to };
  }
  if (preset === '3m') {
    const d = new Date(now);
    d.setMonth(d.getMonth() - 3);
    return { from: iso(d), to };
  }
  return { from: `${now.getFullYear()}-01-01`, to };
}

@Component({
  selector: 'app-date-range-chips',
  standalone: true,
  imports: [CommonModule, FormsModule, DialogDirective],
  templateUrl: './date-range-chips.component.html',
  styleUrl: './date-range-chips.component.scss',
})
export class DateRangeChipsComponent {
  @Input() active: DatePreset | null = 'month';
  @Input() includeAll = false;
  @Output() rangeChange = new EventEmitter<DateRangeChange>();

  showCalendar = false;
  customFrom = '';
  customTo = '';

  get presets(): { id: DatePreset; label: string }[] {
    const base: { id: DatePreset; label: string }[] = [
      { id: 'month', label: 'Mes en curso' },
      { id: '30d', label: '30 días' },
      { id: '3m', label: '3 meses' },
      { id: 'year', label: 'Año' },
      { id: 'custom', label: 'Personalizado' },
    ];
    return this.includeAll ? [{ id: 'all', label: 'Histórico' }, ...base] : base;
  }

  apply(preset: DatePreset): void {
    if (preset === 'custom') {
      this.showCalendar = true;
      const now = new Date();
      this.customFrom = this.customFrom || new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
      this.customTo = this.customTo || now.toISOString().slice(0, 10);
      return;
    }
    this.showCalendar = false;
    const range = rangeForPreset(preset);
    this.rangeChange.emit({ preset, from: range.from, to: range.to });
  }

  applyCustom(): void {
    this.showCalendar = false;
    this.rangeChange.emit({ preset: 'custom', from: this.customFrom, to: this.customTo });
  }

  closeCalendar(): void {
    this.showCalendar = false;
  }
}
