import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderToString } from "react-dom/server";
import { afterEach, expect, test, vi } from "vitest";
import { EpisodeForm } from "./EpisodeForm";

const episode = { id: 2, work_id: 5, title: "題", body: "本文", status: "published" as const, published_at: "2026-01-01T00:00:00Z" };
const editor = <EpisodeForm workId={5} episode={episode} />;

function api(response: Promise<Response>) {
  const fetcher = vi.fn().mockResolvedValueOnce(Response.json({ token: "token" })).mockReturnValueOnce(response);
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("@AC-F9174-1 published controls are disabled before hydration", () => {
  const container = document.createElement("div");
  container.innerHTML = renderToString(editor);
  for (const name of ["更新する", "下書きに戻す"]) {
    expect(within(container).getByRole("button", { name })).toBeDisabled();
  }
});

test("@AC-F9174-2 Enter submits an edit and blocks simultaneous withdrawal", async () => {
  let finish!: (response: Response) => void;
  const fetcher = api(new Promise((resolve) => { finish = resolve; }));
  render(editor);
  await userEvent.type(screen.getByLabelText("エピソードタイトル"), "名{Enter}");
  expect(fetcher).toHaveBeenLastCalledWith("/api/my/works/5/episodes/2/publication", expect.objectContaining({
    method: "PUT", body: JSON.stringify({ title: "題名", body: "本文" }), headers: expect.objectContaining({ "X-CSRF-TOKEN": "token" }),
  }));
  for (const name of ["更新する", "下書きに戻す"]) {
    expect(screen.getByRole("button", { name })).toBeDisabled();
  }
  finish(Response.json({ ...episode, title: "題名" }));
  expect(await screen.findByText("エピソードを更新しました。")).toHaveAttribute("role", "status");
});

test("@AC-F9174-4 withdrawal sends no content and retains edits", async () => {
  const fetcher = api(Promise.resolve(Response.json({ ...episode, status: "draft", published_at: null })));
  render(editor);
  await userEvent.type(screen.getByLabelText("本文"), "変更");
  await userEvent.click(screen.getByRole("button", { name: "下書きに戻す" }));
  expect(await screen.findByText("下書きに戻しました。")).toHaveAttribute("role", "status");
  expect(fetcher).toHaveBeenLastCalledWith("/api/my/works/5/episodes/2/publication", expect.objectContaining({
    method: "DELETE", headers: expect.objectContaining({ "X-CSRF-TOKEN": "token" }),
  }));
  expect(fetcher.mock.calls[1][1].body).toBeUndefined();
  expect(screen.getByLabelText("本文")).toHaveValue("本文変更");
  expect(screen.getByRole("button", { name: "下書き保存" })).toBeEnabled();
});

test("@AC-F9174-3 refused edits show the submission limit", async () => {
  api(Promise.resolve(new Response(null, { status: 429 })));
  render(editor);
  await userEvent.click(screen.getByRole("button", { name: "更新する" }));
  expect(await screen.findByText(/エピソードを保存できる回数の上限/)).toBeVisible();
});
