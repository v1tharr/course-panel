// Тонкая обёртка над Telegram WebApp. В обычном браузере всё безопасно «не делает ничего».
type TgWebApp = {
  initData: string;
  colorScheme?: "light" | "dark";
  ready(): void;
  expand(): void;
  disableVerticalSwipes?(): void;
  onEvent(name: string, cb: () => void): void;
  offEvent(name: string, cb: () => void): void;
  BackButton: { show(): void; hide(): void; onClick(cb: () => void): void; offClick(cb: () => void): void };
  HapticFeedback?: { impactOccurred(s: string): void; notificationOccurred(s: string): void };
  themeParams?: Record<string, string>;
  openLink?(url: string): void;
};

export const tg = (): TgWebApp | undefined => (window as unknown as { Telegram?: { WebApp?: TgWebApp } }).Telegram?.WebApp;

export const initData = (): string => tg()?.initData ?? "";
export const inTelegram = (): boolean => !!initData();

export function applyTheme(): void {
  const w = tg();
  const dark = w?.colorScheme ? w.colorScheme === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const p = w?.themeParams;
  if (p?.accent_text_color || p?.button_color) {
    document.documentElement.style.setProperty("--accent", p.button_color || p.accent_text_color);
  }
}

export function initTelegram(): void {
  const w = tg();
  try {
    w?.ready();
    w?.expand();
    w?.disableVerticalSwipes?.();
  } catch {
    /* старые клиенты */
  }
  applyTheme();
  w?.onEvent("themeChanged", applyTheme);
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);
}

export function haptic(kind: "light" | "success" | "error" = "light"): void {
  const h = tg()?.HapticFeedback;
  if (!h) return;
  if (kind === "light") h.impactOccurred("light");
  else h.notificationOccurred(kind);
}

export function openExternal(url: string): void {
  if (!url) return;
  const w = tg();
  if (w?.openLink) w.openLink(url);
  else window.open(url, "_blank", "noopener,noreferrer");
}

export function useBackButton(active: boolean, onBack: () => void): void {
  // реализовано в App через useEffect — здесь только низкоуровневые вызовы
  const b = tg()?.BackButton;
  if (!b) return;
  if (active) {
    b.show();
    b.onClick(onBack);
  }
}
