"use client";

import { type FormEvent, useState, useSyncExternalStore } from "react";
import {
  createEpisode,
  publishEpisode,
  saveEpisode,
  unpublishEpisode,
  updatePublishedEpisode,
  type EpisodeSaveResult,
} from "@/lib/api/episodeMutations";
import type { Episode } from "@/lib/api/myEpisodes";
import { navigateTo } from "@/lib/navigation";
import { EpisodeRateLimitNotice } from "@/app/my/_components/EpisodeRateLimitNotice/EpisodeRateLimitNotice";
import { FieldError, FormError } from "@/app/my/works/_components/FieldError/FieldError";
import styles from "./EpisodeForm.module.css";

type Props = { workId: number; episode?: Episode };

// 描画先で値が決まり、購読する変更通知は無い。
const subscribeToHydration = () => () => {};

// 話の執筆の画面のフォーム。新しい話は下書きとして作り、続きは作った話の執筆の画面で書く(AC-F4-1、AC-F4-2)。
// 公開はフォームの内容を保存して公開する(AC-F4-6)
export function EpisodeForm({ workId, episode }: Props) {
  const hydrated = useSyncExternalStore(subscribeToHydration, () => true, () => false);
  const [title, setTitle] = useState(episode?.title ?? "");
  const [body, setBody] = useState(episode?.body ?? "");
  const [errors, setErrors] = useState<Record<string, string[]>>({});
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState(episode?.status);
  const [message, setMessage] = useState("");
  const [rateLimited, setRateLimited] = useState(false);
  const submitDisabled = !hydrated || sending;

  async function submit(send: () => Promise<EpisodeSaveResult>, onSuccess: (saved: Episode) => void) {
    setSending(true);
    setMessage("");
    const result = await send();
    setSending(false);
    if (!result.ok) {
      setErrors(result.errors);
      setRateLimited(result.rateLimited === true);
      return;
    }
    setRateLimited(false);
    setErrors({});
    onSuccess(result.episode);
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = { title, body };
    if (episode === undefined) {
      void submit(
        () => createEpisode(workId, input),
        (created) => navigateTo(`/my/works/${workId}/episodes/${created.id}/edit`),
      );
      return;
    }
    if (status === "published") {
      void submit(
        () => updatePublishedEpisode(workId, episode.id, input),
        () => setMessage("エピソードを更新しました。"),
      );
      return;
    }
    void submit(
      () => saveEpisode(workId, episode.id, input),
      () => setMessage("下書きを保存しました。"),
    );
  }

  function handleUnpublish(id: number) {
    void submit(
      () => unpublishEpisode(workId, id),
      () => {
        setStatus("draft");
        setMessage("下書きに戻しました。");
      },
    );
  }

  function handlePublish(id: number) {
    void submit(
      () => publishEpisode(workId, id, { title, body }),
      () => navigateTo(`/my/works/${workId}`),
    );
  }

  function edit(update: () => void) {
    update();
    setMessage("");
  }

  return (
    <form className={styles.form} aria-label="エピソードの執筆" onSubmit={handleSubmit} noValidate>
      <div className={styles.toolbar}>
        <p role="status" className={styles.saved}>
          {message}
        </p>
        {status === "published" && episode ? (
          <>
            <button className={styles.draft} type="button" disabled={submitDisabled} onClick={() => handleUnpublish(episode.id)}>
              下書きに戻す
            </button>
            <button className={styles.publish} type="submit" disabled={submitDisabled}>
              更新する
            </button>
          </>
        ) : (
          <>
            <button className={styles.draft} type="submit" disabled={submitDisabled}>
              下書き保存
            </button>
            {episode !== undefined && (
              <button className={styles.publish} type="button" disabled={submitDisabled} onClick={() => handlePublish(episode.id)}>
                公開する
              </button>
            )}
          </>
        )}
      </div>
      <FormError messages={errors.form} />
      {rateLimited && <EpisodeRateLimitNotice />}
      <label className={styles.label} htmlFor="episode-title">
        エピソードタイトル
      </label>
      <input
        id="episode-title"
        className={styles.title}
        type="text"
        placeholder="エピソードタイトルを入力…"
        value={title}
        disabled={!hydrated}
        aria-invalid={errors.title !== undefined}
        aria-describedby="episode-title-error"
        onChange={(event) => edit(() => setTitle(event.target.value))}
      />
      <FieldError id="episode-title-error" messages={errors.title} />
      <label className={styles.label} htmlFor="episode-body">
        本文
      </label>
      <textarea
        id="episode-body"
        className={styles.body}
        placeholder="本文を入力…"
        value={body}
        disabled={!hydrated}
        aria-invalid={errors.body !== undefined}
        aria-describedby="episode-body-error"
        onChange={(event) => edit(() => setBody(event.target.value))}
      />
      <p className={styles.counter}>{body.length}文字</p>
      <FieldError id="episode-body-error" messages={errors.body} />
    </form>
  );
}
