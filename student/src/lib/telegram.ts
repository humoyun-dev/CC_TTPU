/**
 * Telegram Mini App bilan ishlash — bitta joyda.
 *
 * `telegram-web-app.js` (index.html) `window.Telegram.WebApp` ni qo'yadi. Oddiy
 * brauzerda ham u mavjud, faqat `initData` BO'SH — shuning uchun "Mini App
 * ichidamizmi" degan savolga `initData` javob beradi, obyektning borligi emas.
 */
type WebApp = {
  initData?: string;
  ready?: () => void;
  expand?: () => void;
  openTelegramLink?: (url: string) => void;
};

export function webApp(): WebApp | undefined {
  return (window as { Telegram?: { WebApp?: WebApp } }).Telegram?.WebApp;
}

/** Telegram ichidan ochilgan va imzolangan initData bor. */
export function miniAppInitData(): string {
  return webApp()?.initData ?? "";
}

/**
 * Ilova chizilgach Telegram'ga xabar beriladi (aks holda yuklanish "spinner"i
 * ortiqcha turadi) va oyna to'liq balandlikka ochiladi: yarim ekranda kabinet
 * sahifalari sig'maydi, talaba esa ochish uchun tortish kerakligini bilmaydi.
 */
export function initMiniApp(): void {
  const tg = webApp();
  if (!tg?.initData) return;
  tg.ready?.();
  tg.expand?.();
}

/*
 * Mini App'da "Chiqish" bosilsa, login sahifasi initData'ni ko'rib DARHOL qayta
 * kirib qo'yardi — tugma hech narsa qilmagandek ko'rinardi. Bayroq shu oyna
 * yopilguncha (sessionStorage) avtomatik kirishni o'chiradi; "Telegram orqali
 * kirish" tugmasi esa ishlayveradi.
 */
const SKIP_KEY = "tg-autologin-off";

export const autoLogin = {
  disabled: (): boolean => {
    try {
      return sessionStorage.getItem(SKIP_KEY) === "1";
    } catch {
      return false;
    }
  },
  disable: (): void => {
    try {
      sessionStorage.setItem(SKIP_KEY, "1");
    } catch {
      /* xususiy rejim — bayroqsiz ham ishlaydi, faqat qayta kirib qoladi */
    }
  },
  enable: (): void => {
    try {
      sessionStorage.removeItem(SKIP_KEY);
    } catch {
      /* yuqoridagi bilan bir xil */
    }
  },
};
