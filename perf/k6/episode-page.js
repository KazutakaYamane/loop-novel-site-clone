// 話ページの p95 とスループットを測る。perf/k6/run.sh から grafana/k6 のコンテナで動かす。
// 公開済みの話を Laravel の公開 API からすべて集め、仮想ユーザーが毎回ランダムに 1 つ開く。
// ウォームアップの間の結果は集計から外す(初回のコンパイルや接続の確立を含めないため)。
import http from "k6/http";
import { check, fail } from "k6";

const target = __ENV.TARGET || "page";
const baseUrl = __ENV.BASE_URL || "http://perf-web:3000";
const apiUrl = __ENV.API_URL || "http://nginx:8080";
const vus = Number(__ENV.VUS || 10);
const warmup = __ENV.WARMUP || "10s";
const duration = __ENV.DURATION || "30s";

function seconds(value) {
  const match = /^(\d+)(s|m)$/.exec(value);
  if (match === null) {
    fail(`期間は 30s や 1m の形で指定する: ${value}`);
  }
  return Number(match[1]) * (match[2] === "m" ? 60 : 1);
}

export const options = {
  summaryTrendStats: ["avg", "p(50)", "p(95)", "p(99)", "max"],
  scenarios: {
    warmup: { executor: "constant-vus", vus, duration: warmup, gracefulStop: "5s" },
    measure: { executor: "constant-vus", vus, duration, startTime: `${seconds(warmup) + 5}s`, gracefulStop: "5s" },
  },
  // 閾値は合否のためではなく、計測の区間だけの集計を要約に出すために置く
  thresholds: {
    "http_req_duration{scenario:measure}": ["p(95)>=0"],
    "http_reqs{scenario:measure}": ["count>=0"],
    "http_req_failed{scenario:measure}": ["rate>=0"],
    "checks{scenario:measure}": ["rate>=0"],
  },
};

function getJson(url) {
  const response = http.get(url, { headers: { Accept: "application/json" } });
  if (response.status !== 200) {
    fail(`GET ${url} が ${response.status} を返した`);
  }
  return response.json();
}

export function setup() {
  const episodes = [];
  for (let page = 1; ; page += 1) {
    const arrivals = getJson(`${apiUrl}/api/new-arrivals?page=${page}`);
    for (const work of arrivals.data) {
      const detail = getJson(`${apiUrl}/api/works/${work.id}`);
      for (const episode of detail.data.episodes) {
        episodes.push({ workId: work.id, episodeId: episode.id, title: episode.title });
      }
    }
    if (arrivals.links.next === null) {
      break;
    }
  }
  if (episodes.length === 0) {
    fail("公開済みの話が無い。シードを入れてから測る");
  }
  return { episodes };
}

export default function (data) {
  const episode = data.episodes[Math.floor(Math.random() * data.episodes.length)];
  const path = `/works/${episode.workId}/episodes/${episode.episodeId}`;
  if (target === "api") {
    const response = http.get(`${apiUrl}/api${path}`, { headers: { Accept: "application/json" }, tags: { name: "api" } });
    check(response, { "200 で話を返す": (r) => r.status === 200 && r.json("data.id") === episode.episodeId });
    return;
  }
  const response = http.get(`${baseUrl}${path}`, { tags: { name: "page" } });
  check(response, { "200 で話のタイトルを描く": (r) => r.status === 200 && r.body.includes("<h1") });
}

function metric(data, name, stat) {
  const entry = data.metrics[`${name}{scenario:measure}`];
  return entry === undefined ? NaN : entry.values[stat];
}

export function handleSummary(data) {
  const requests = metric(data, "http_reqs", "count");
  const result = {
    target,
    vus,
    warmup,
    duration,
    requests,
    throughput_rps: Number((requests / seconds(duration)).toFixed(1)),
    p50_ms: Number(metric(data, "http_req_duration", "p(50)").toFixed(1)),
    p95_ms: Number(metric(data, "http_req_duration", "p(95)").toFixed(1)),
    p99_ms: Number(metric(data, "http_req_duration", "p(99)").toFixed(1)),
    max_ms: Number(metric(data, "http_req_duration", "max").toFixed(1)),
    failed_rate: metric(data, "http_req_failed", "rate"),
    checks_rate: metric(data, "checks", "rate"),
  };
  return { stdout: `${JSON.stringify(result, null, 2)}\n` };
}
