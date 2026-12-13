import { fetchCsrfToken } from "@/lib/api/csrfToken";
import { reportExpiredDemoSession } from "@/lib/api/sessionExpired";
import { isEpisodeRateLimited } from "./episodeRateLimit";
import type { Episode } from "./myEpisodes";

export type EpisodeInput = { title: string; body: string };

// errors は Laravel の確かめのエラー(項目ごとの文言)。項目に結び付かない失敗は form に入れる。
// rateLimited は送信回数の上限に当たったこと(AC-F4-9)
export type EpisodeSaveResult =
  | { ok: true; episode: Episode }
  | { ok: false; errors: Record<string, string[]>; rateLimited?: true };

const RETRY = { form: ["保存できませんでした。時間をおいてもう一度お試しください。"] };

async function send(path: string, ...[method, input]: ["POST" | "PUT", EpisodeInput] | ["DELETE"]): Promise<EpisodeSaveResult> {
  const token = await fetchCsrfToken();
  if (token === null) {
    return { ok: false, errors: RETRY };
  }
  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": "application/json", "X-CSRF-TOKEN": token },
    body: JSON.stringify(input),
  });
  if (reportExpiredDemoSession(response)) {
    return { ok: false, errors: RETRY };
  }
  if (response.ok) {
    const episode: Episode = await response.json();
    return { ok: true, episode };
  }
  if (response.status === 403) {
    return { ok: false, errors: { form: ["このエピソードは編集できません。"] } };
  }
  if (response.status === 409) {
    const { message }: { message: string } = await response.json();
    return { ok: false, errors: { form: [message] } };
  }
  if (response.status === 422) {
    const { errors }: { errors: Record<string, string[]> } = await response.json();
    return { ok: false, errors };
  }
  if (isEpisodeRateLimited(response)) {
    return { ok: false, errors: {}, rateLimited: true };
  }
  return { ok: false, errors: RETRY };
}

export function createEpisode(workId: number, input: EpisodeInput): Promise<EpisodeSaveResult> {
  return send(`/api/my/works/${workId}/episodes`, "POST", input);
}

export function saveEpisode(workId: number, episodeId: number, input: EpisodeInput): Promise<EpisodeSaveResult> {
  return send(`/api/my/works/${workId}/episodes/${episodeId}`, "PUT", input);
}

// 公開はフォームの内容を保存してから公開する。本文が空なら Laravel が 422 で拒む(AC-F4-6)
export function publishEpisode(workId: number, episodeId: number, input: EpisodeInput): Promise<EpisodeSaveResult> {
  return send(`/api/my/works/${workId}/episodes/${episodeId}/publication`, "POST", input);
}

export function updatePublishedEpisode(workId: number, episodeId: number, input: EpisodeInput): Promise<EpisodeSaveResult> {
  return send(`/api/my/works/${workId}/episodes/${episodeId}/publication`, "PUT", input);
}

export function unpublishEpisode(workId: number, episodeId: number): Promise<EpisodeSaveResult> {
  return send(`/api/my/works/${workId}/episodes/${episodeId}/publication`, "DELETE");
}
