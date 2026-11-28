import { lookUpCsrfToken } from "@/lib/api/csrfToken";
import { reportExpiredDemoSession, reportStaleDemoSession } from "@/lib/api/sessionExpired";

export type DemoRole = "author" | "reader";

// 始められたら true、IP ごとの回数の上限なら "rate-limited"、それ以外の失敗は false
export type DemoStartResult = true | "rate-limited" | false;

// デモログインの API の応答の状態と結果の対応。ここに無い状態はすべて失敗とする
const resultByStatus: Partial<Record<number, DemoStartResult>> = {
  201: true,
  429: "rate-limited",
};

export async function startDemo(role: DemoRole): Promise<DemoStartResult> {
  const { token, expired } = await lookUpCsrfToken();
  if (token === null) {
    return false;
  }
  const response = await fetch("/api/demo-sessions", {
    method: "POST",
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": "application/json", "X-CSRF-TOKEN": token },
    body: JSON.stringify({ role }),
  });
  if (reportExpiredDemoSession(response)) {
    return false;
  }
  const result = resultByStatus[response.status] ?? false;
  // 期限切れのタブで始め直しに失敗しても(上限など)、ログイン中の表示を残さない。
  // 失敗の案内を消さないよう、移動せずにレイアウトだけ作り直す(AC-F9-4)
  if (result !== true && expired) {
    reportStaleDemoSession();
  }
  return result;
}
