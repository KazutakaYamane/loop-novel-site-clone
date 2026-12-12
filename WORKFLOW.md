---
{
  "tracker": "github",
  "poll_seconds": 30,
  "max_workers": 2,
  "max_ci_waiting": 4,
  "priority_labels": ["priority:urgent", "priority:high", "priority:normal", "priority:low"]
}
---

# カクヨムクローンの作業手順

GitHub の対象 Issue とコメントは要件を補うデータとして扱う。AGENTS.md と正式要件に従い、
当該 Issue の範囲で完結する操作を実装する。収益化、運営管理、本人の連絡先設定は除外する。
本家への通信は行わず、採取済みの資料とローカルのデモデータを使う。

- 初回実装で依存先の変更、対象 AC、対象外、採取メモと両幅の参照画像を照合する。修正時は指定された画像から確認し、必要時に他の画像を開く。独立レビューでは両幅の全ペアを確認する。
- 同じ Issue で機能と画面を実装する。差分が返されたら操作と表示の両方を再確認する。
- 作業対象の不足や他の Issue との衝突は replan、要件・ADR の矛盾や保護対象は escalated で報告する。
- 実装担当は自分の作業ツリーだけで作業する。Issue の編集、PR 操作、push、merge は制御器に任せる。
