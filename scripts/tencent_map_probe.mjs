#!/usr/bin/env node
// 腾讯地图标准 POI 公开索引复核：无头 Chrome + CDP 自动检索并生成证据。

import { existsSync } from "node:fs";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";

const cdpBase = (process.env.CDP_URL || "http://127.0.0.1:9224").replace(/\/+$/, "");
const root = process.cwd();
const reportsDir = path.join(root, "reports");

const queries = [
  "深圳宝安体育场",
  "深圳市华信松汽车服务有限公司幸福海岸分公司",
  "华信松汽车",
  "老周修车",
  "幸福海岸花园7栋104-105铺",
  "18682417667",
  "0755-23340534",
];
const controlQuery = queries[0];
const oldInfoPattern =
  /宝源南路\s*276|13537862708|08[:：]00\s*[-—~至到]\s*(19|20)[:：]00/;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

class CdpClient {
  constructor(webSocketUrl) {
    this.webSocketUrl = webSocketUrl;
    this.sequence = 0;
    this.pending = new Map();
  }

  async connect() {
    this.socket = new WebSocket(this.webSocketUrl);
    await new Promise((resolve, reject) => {
      this.socket.addEventListener("open", resolve, { once: true });
      this.socket.addEventListener(
        "error",
        () => reject(new Error("Chrome CDP 连接失败")),
        { once: true },
      );
    });
    this.socket.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      const pending = this.pending.get(message.id);
      if (!pending) return;
      this.pending.delete(message.id);
      if (message.error) pending.reject(new Error(JSON.stringify(message.error)));
      else pending.resolve(message.result);
    });
  }

  send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++this.sequence;
      this.pending.set(id, { resolve, reject });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }

  async evaluate(expression) {
    const result = await this.send("Runtime.evaluate", {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (result.exceptionDetails) {
      throw new Error(JSON.stringify(result.exceptionDetails));
    }
    return result.result?.value;
  }

  close() {
    this.socket.close();
  }
}

async function cdpAlive() {
  try {
    const response = await fetch(`${cdpBase}/json/version`, {
      signal: AbortSignal.timeout(1500),
    });
    return response.ok;
  } catch {
    return false;
  }
}

function findChrome() {
  const candidates = [
    process.env.CHROME_PATH,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
  ].filter(Boolean);
  return candidates.find((candidate) => existsSync(candidate));
}

async function ensureBrowser() {
  if (await cdpAlive()) {
    return { spawned: false, profileDir: "" };
  }
  const chromePath = findChrome();
  if (!chromePath) {
    throw new Error("未找到可用的 Chrome/Chromium 可执行文件");
  }
  const profileDir = await mkdtemp(path.join(os.tmpdir(), "hxscar-map-profile."));
  const port = new URL(cdpBase).port || "9224";
  const child = spawn(
    chromePath,
    [
      "--headless=new",
      `--remote-debugging-port=${port}`,
      `--user-data-dir=${profileDir}`,
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-gpu",
      "about:blank",
    ],
    { stdio: "ignore", detached: false },
  );
  for (let attempt = 0; attempt < 20; attempt += 1) {
    await sleep(500);
    if (await cdpAlive()) {
      return { spawned: true, profileDir, child };
    }
  }
  child.kill("SIGTERM");
  throw new Error("无头 Chrome 启动超时");
}

async function createTarget(url) {
  const response = await fetch(`${cdpBase}/json/new?${encodeURIComponent(url)}`, {
    method: "PUT",
  });
  if (!response.ok) {
    throw new Error(`无法新建标签页，HTTP ${response.status}`);
  }
  return response.json();
}

async function closeTarget(id) {
  try {
    await fetch(`${cdpBase}/json/close/${id}`);
  } catch {
    // 标签页关闭失败不影响复核结果。
  }
}

async function waitForSearchInput(client) {
  const startedAt = Date.now();
  while (Date.now() - startedAt < 25000) {
    const ready = await client.evaluate(`(() => {
      const input = document.querySelector("#PoiSearch");
      const button = document.querySelector("#POISearchButton");
      if (!input || !button) return false;
      const rect = input.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    })()`);
    if (ready) return true;
    await sleep(1000);
  }
  throw new Error("腾讯地图搜索框加载超时");
}

function cleanText(text) {
  return (text || "").replace(/[ \t]+\n/g, "\n").trim();
}

function analyzeText(text) {
  const numbers = [...text.matchAll(/找到\s*(\d+)\s*条结果/g)];
  const found = numbers.some((match) => Number(match[1]) > 0);
  const noResult = /没有找到结果|未找到|找不到/.test(text);
  const stale = found && oldInfoPattern.test(text);
  return { found, noResult, stale };
}

async function probeOne(query) {
  // forceWAN 阻止页面误判内网环境后跳转到 pc.map.woa.com。
  const target = await createTarget("https://map.qq.com/?forceWAN=1");
  const client = new CdpClient(target.webSocketDebuggerUrl);
  try {
    await client.connect();
    await waitForSearchInput(client);
    await client.evaluate(`(() => {
      const input = document.querySelector("#PoiSearch");
      input.focus();
      input.value = ${JSON.stringify(query)};
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
      return true;
    })()`);
    await sleep(600);
    await client.evaluate(`document.querySelector("#POISearchButton").click()`);

    const startedAt = Date.now();
    let previousText = "";
    let stableCount = 0;
    let latestText = "";
    while (Date.now() - startedAt < 30000) {
      await sleep(1000);
      const href = await client.evaluate("location.href");
      if (href.startsWith("chrome-error://")) {
        throw new Error(`页面跳转异常：${href}`);
      }
      const text = cleanText(await client.evaluate("document.body?.innerText || ''"));
      latestText = text;
      const finished = /找到\s*\d+\s*条结果|没有找到结果|未找到|找不到/.test(text);
      if (finished && text === previousText) {
        stableCount += 1;
      } else {
        stableCount = 0;
      }
      previousText = text;
      if (finished && stableCount >= 2) break;
    }

    const verdict = analyzeText(latestText);
    return {
      query,
      found: verdict.found,
      noResult: verdict.noResult,
      stale: verdict.stale,
      excerpt: verdict.found ? latestText.slice(0, 2000) : "",
    };
  } finally {
    client.close();
    await closeTarget(target.id);
  }
}

function shanghaiParts(date = new Date()) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
  const map = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  return {
    date: `${map.year}-${map.month}-${map.day}`,
    time: `${map.hour}:${map.minute}`,
    compact: `${map.hour}${map.minute}`,
  };
}

function buildMarkdown({ checkedAt, stamp, jsonName, results }) {
  const control = results.find((item) => item.query === controlQuery);
  const targets = results.filter((item) => item.query !== controlQuery);
  const hits = targets.filter((item) => item.found);
  const rows = results
    .map((item) => {
      const label =
        item.query === controlQuery ? `${item.query}（对照）` : item.query;
      let cell = "0";
      if (item.found) {
        cell = item.stale ? "有结果（疑似旧资料）" : "有结果";
      }
      return `| ${label} | ${cell} |`;
    })
    .join("\n");

  let judgment;
  if (!control?.found) {
    judgment = [
      "- 腾讯地图公开搜索异常：对照词未返回结果，本轮复核暂不下结论。",
      "- 状态继续维持 `review`。",
    ];
  } else if (!hits.length) {
    judgment = [
      "- 腾讯地图公开搜索正常，对照词有结果。",
      "- 标准 POI 仍未公开可检索。",
      "- 状态继续维持 `review`。",
    ];
  } else {
    const detailHits = hits.filter((item) =>
      /(汽修|汽车服务|门店|店|电话|营业时间|点评|地址[:：])/.test(item.excerpt),
    );
    judgment = ["- 腾讯地图公开搜索正常，对照词有结果。"];
    if (detailHits.length) {
      judgment.push(
        `- 以下查询词出现带详情的结果：${detailHits.map((item) => item.query).join("、")}。`,
        "- 需要人工核对名称、地址、电话、营业时间，以及是否存在重复 POI。",
        "- 核对完成前状态暂维持 `review`。",
      );
    } else {
      judgment.push(
        `- 以下查询词出现地图匹配结果：${hits.map((item) => item.query).join("、")}。`,
        "- 结果页未展示可核对的门店名称、地址、电话与营业时间，不能认定标准 POI 已收录。",
        "- 建议人工在腾讯地图中点击结果标记核对；状态继续维持 `review`。",
      );
    }
  }

  return [
    `# 腾讯地图标准 POI 公开索引复核｜${stamp.date} ${stamp.time}`,
    "",
    `- 复核时间：${checkedAt}`,
    "",
    "## 复核结果",
    "",
    "| 查询词 | 结果 |",
    "|---|---:|",
    rows,
    "",
    "## 判断",
    "",
    ...judgment,
    "",
    `原始证据见 \`reports/${jsonName}\`。`,
    "",
  ].join("\n");
}

async function main() {
  const browser = await ensureBrowser();
  try {
    const results = [];
    for (const query of queries) {
      console.log(`腾讯地图复核：${query}`);
      const result = await probeOne(query);
      results.push(result);
      console.log(
        `  ${result.found ? "有结果" : "无结果"}${
          result.stale ? "（疑似旧资料）" : ""
        }`,
      );
    }

    const checkedAt = new Date().toISOString();
    const stamp = shanghaiParts();
    const jsonName = `tencent-map-index-${stamp.date}-${stamp.compact}.json`;
    const jsonPath = path.join(reportsDir, jsonName);
    const markdownPath = path.join(
      reportsDir,
      `recheck-${stamp.date}-tencent-map.md`,
    );
    const payload = {
      checkedAt,
      url: "https://map.qq.com/",
      results,
    };
    await mkdir(reportsDir, { recursive: true });
    await writeFile(jsonPath, `${JSON.stringify(payload, null, 2)}\n`, "utf8");
    await writeFile(
      markdownPath,
      buildMarkdown({ checkedAt, stamp, jsonName, results }),
      "utf8",
    );
    console.log(`已保存：reports/${jsonName}`);
    console.log(`已保存：reports/recheck-${stamp.date}-tencent-map.md`);
  } finally {
    if (browser.spawned) {
      browser.child.kill("SIGTERM");
      await sleep(500);
      await rm(browser.profileDir, { recursive: true, force: true });
    }
  }
}

main().catch((error) => {
  console.error(`腾讯地图复核失败：${error.message}`);
  process.exit(1);
});
