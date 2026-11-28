import { announceExpiredDemoSession, isDemoSessionExpired } from "./sessionExpired";

export type CsrfTokenLookup = { token: string | null; expired: boolean };

// 安全でないオリジン(http の E2E など)ではブラウザが Sec-Fetch-Site を付けないので、
// 更新の操作の前にセッションの CSRF トークンを取って X-CSRF-TOKEN に付ける(docs/adr/0015)。
// デモログインは期限切れのセッションからでも始められるよう、期限切れかどうかを返すだけにする
export async function lookUpCsrfToken(): Promise<CsrfTokenLookup> {
  const response = await fetch("/api/csrf-token", {
    headers: { Accept: "application/json" },
    credentials: "same-origin",
    cache: "no-store",
  });
  const expired = isDemoSessionExpired(response);
  if (!response.ok) {
    return { token: null, expired };
  }
  const { token }: { token: string } = await response.json();
  return { token, expired };
}

// ログイン中の操作のためのトークン。セッションが期限切れなら、デモを始め直す案内へ移る
export async function fetchCsrfToken(): Promise<string | null> {
  const { token, expired } = await lookUpCsrfToken();
  if (expired) {
    announceExpiredDemoSession();
    return null;
  }
  return token;
}
