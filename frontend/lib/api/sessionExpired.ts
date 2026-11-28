export const DEMO_SESSION_EXPIRED_EVENT = "demo-session-expired";
// 期限切れのセッションのまま、ページを離れずにレイアウトだけ作り直してほしいときの通知
export const DEMO_SESSION_STALE_EVENT = "demo-session-stale";

export function isDemoSessionExpired(response: Response): boolean {
  return response.headers.get("X-Demo-Session-Expired") === "1";
}

export function announceExpiredDemoSession(): void {
  window.dispatchEvent(new Event(DEMO_SESSION_EXPIRED_EVENT));
}

export function reportExpiredDemoSession(response: Response): boolean {
  if (!isDemoSessionExpired(response)) {
    return false;
  }

  announceExpiredDemoSession();
  return true;
}

export function reportStaleDemoSession(): void {
  window.dispatchEvent(new Event(DEMO_SESSION_STALE_EVENT));
}
