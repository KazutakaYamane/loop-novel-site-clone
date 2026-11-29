// 公開ページのキャッシュに付けるタグ。Laravel が公開・作品の更新・リセットの後に
// app/internal/revalidate を呼び、このタグのキャッシュをまとめて捨てさせる(docs/adr/0035)
export const PUBLIC_PAGES_TAG = "public-pages";
