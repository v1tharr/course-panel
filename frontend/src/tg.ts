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
  setHeaderColor?(color: string): void;
  setBackgroundColor?(color: string): void;
};

const THEME_KEY = "cp_theme";
export type Theme = "light" | "dark";

export const tg = (): TgWebApp | undefined => (window as unknown as { Telegram?: { WebApp?: TgWebApp } }).Telegram?.WebApp;

export const initData = (): string => tg()?.initData ?? "";
export const inTelegram = (): boolean => !!initData();

function savedTheme(): Theme | null {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

export function getTheme(): Theme {
  const cur = document.documentElement.dataset.theme;
  if (cur === "light" || cur === "dark") return cur;
  const saved = savedTheme();
  if (saved) return saved;
  const w = tg();
  const dark = w?.colorScheme ? w.colorScheme === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  return dark ? "dark" : "light";
}

export function applyTheme(forced?: Theme): void {
  const w = tg();
  const sysDark = w?.colorScheme ? w.colorScheme === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  const sysTheme: Theme = sysDark ? "dark" : "light";
  const theme: Theme = forced ?? savedTheme() ?? sysTheme;
  document.documentElement.dataset.theme = theme;

  const p = w?.themeParams;
  if (theme === sysTheme && (p?.accent_text_color || p?.button_color)) {
    document.documentElement.style.setProperty("--accent", p.button_color || p.accent_text_color);
  } else {
    document.documentElement.style.removeProperty("--accent");
  }

  const bg = theme === "dark" ? "#060912" : "#e9eefb";
  try {
    w?.setHeaderColor?.(bg);
    w?.setBackgroundColor?.(bg);
  } catch {
    /* старые клиенты */
  }
}

export function toggleTheme(): Theme {
  const next: Theme = getTheme() === "dark" ? "light" : "dark";
  try { localStorage.setItem(THEME_KEY, next); } catch { /* private mode */ }
  applyTheme(next);
  haptic("light");
  return next;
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
  w?.onEvent("themeChanged", () => applyTheme());
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyTheme());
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
