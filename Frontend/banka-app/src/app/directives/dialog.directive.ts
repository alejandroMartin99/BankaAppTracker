import { AfterViewInit, Directive, ElementRef, EventEmitter, HostListener, OnDestroy, Output, inject } from '@angular/core';

/**
 * Semántica de diálogo para popovers: role/aria-modal, foco al abrir,
 * devuelve el foco al cerrar y Escape (o el gesto de escape de VoiceOver) cierra.
 */
@Directive({
  selector: '[appDialog]',
  standalone: true,
  host: {
    role: 'dialog',
    'aria-modal': 'true',
    tabindex: '-1',
  },
})
export class DialogDirective implements AfterViewInit, OnDestroy {
  @Output() dismiss = new EventEmitter<void>();

  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef);
  private previouslyFocused: HTMLElement | null = null;

  ngAfterViewInit(): void {
    this.previouslyFocused = document.activeElement as HTMLElement | null;
    this.el.nativeElement.focus({ preventScroll: true });
  }

  ngOnDestroy(): void {
    if (this.previouslyFocused?.isConnected) this.previouslyFocused.focus({ preventScroll: true });
  }

  @HostListener('keydown.escape', ['$event'])
  onEscape(event: Event): void {
    event.stopPropagation();
    this.dismiss.emit();
  }
}
