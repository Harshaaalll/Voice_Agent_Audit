// A double tap must not answer the chat that opens under the finger. Taps that began before the new screen had been
// there for a moment do nothing. The keyboard is never held back.

export const SETTLE_MS = 500

/** All times are those of `performance.now()` and `event.timeStamp`: they do not follow the phone's clock. */
export class TapGuard {
  private until = -Infinity
  private began: number | null = null

  opened(now: number): void {
    this.until = now + SETTLE_MS
  }

  /** A finger or button went down, or (null) turned out to be scrolling. */
  down(at: number | null): void {
    this.began = at
  }

  tooSoon(click: { detail: number; timeStamp: number }): boolean {
    const began = this.began ?? click.timeStamp
    this.began = null
    return click.detail > 0 && began < this.until // detail 0: Enter, Space or an arrow key
  }
}
