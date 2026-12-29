#!/usr/bin/env node
// WorkBuddy bridge for Span Relay.
//
// Exposes a loopback-only OpenAI Responses API that translates requests to the
// WorkBuddy Chat Completions endpoint using the credential stored by the
// official WorkBuddy desktop client. The credential is decrypted in memory via
// the WorkBuddy Electron executable and is never written to disk.
import http from "node:http";
import os from "node:os";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { createHash, timingSafeEqual } from "node:crypto";

import { createWorkBuddyClient, normalizeRegion } from "./workbuddy.mjs";
import { toChatRequest, toResponseEvents } from "./responses.mjs";
import { prepareRoutedRequest } from "./normalize.mjs";

const runFile = promisify(execFile);
const PORT = Number(process.env.WB_PORT || 0);
const TOKEN = process.env.WB_TOKEN || "";
const REGIONS = (process.env.WB_REGIONS || "cn")
  .split(",")
  .map((value) => value.trim())
  .filter(Boolean);
const CLIENT_VERSION = process.env.WB_CLIENT_VERSION || "5.13.2";
const CLIENT_VERSION_CN =
  process.env.WB_CLIENT_VERSION_CN || CLIENT_VERSION;
const CLIENT_VERSION_INTL =
  process.env.WB_CLIENT_VERSION_INTL || CLIENT_VERSION;
const DEFAULT_CN_ELECTRON =
  "/Applications/WorkBuddy.app/Contents/MacOS/Electron";
const DEFAULT_INTL_ELECTRON =
  "/Applications/WorkBuddy AI.app/Contents/MacOS/Electron";

function electronFor(region) {
  const normalized = normalizeRegion(region);
  if (process.env.WB_ELECTRON) return process.env.WB_ELECTRON;
  if (normalized === "global") {
    return process.env.WB_ELECTRON_INTL || DEFAULT_INTL_ELECTRON;
  }
  return process.env.WB_ELECTRON_CN || DEFAULT_CN_ELECTRON;
}

async function localKey(region) {
  const bin = electronFor(region);
  const { stdout } = await runFile(
    bin,
    [
      "-e",
      "process.stdout.write(String(process._linkedBinding(\"electron_browser_workbuddy_storage\").loggerGet()))",
    ],
    {
      env: { ...process.env, ELECTRON_RUN_AS_NODE: "1" },
      windowsHide: true,
      timeout: 10000,
      maxBuffer: 65536,
    }
  );
  const payload = JSON.parse(stdout);
  if (
    !payload ||
    payload.version !== 1 ||
    typeof payload.atRestSecretKey !== "string"
  ) {
    throw new Error("WorkBuddy storage key unavailable");
  }
  return createHash("sha256")
    .update(payload.atRestSecretKey, "utf8")
    .digest();
}

const client = createWorkBuddyClient({
  keyProvider: async (region) => localKey(region),
  identity: async (region) => ({
    clientVersion:
      normalizeRegion(region) === "global"
        ? CLIENT_VERSION_INTL
        : CLIENT_VERSION_CN,
  }),
  env: process.env,
  home: os.homedir(),
});

const modelCache = new Map();
async function modelsFor(region) {
  const normalized = normalizeRegion(region);
  if (!modelCache.has(normalized)) {
    modelCache.set(normalized, client.getModels(normalized));
  }
  return modelCache.get(normalized);
}

function json(response, status, payload) {
  const body = JSON.stringify(payload);
  response.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
  });
  response.end(body);
}

function validLoopbackHost(request) {
  const host = request.headers.host || "";
  return /^127\.0\.0\.1(:\d+)?$/.test(host) || /^\[::1\](:\d+)?$/.test(host);
}

function authorized(request) {
  if (!TOKEN) return true;
  const expected = Buffer.from(TOKEN);
  const header = request.headers.authorization || "";
  if (!header.startsWith("Bearer ")) return false;
  const actual = Buffer.from(header.slice(7));
  return (
    actual.length === expected.length && timingSafeEqual(actual, expected)
  );
}

function regionAndModel(body) {
  const model = body && typeof body.model === "string" ? body.model : "";
  if (model.startsWith("workbuddy-cn/")) {
    return { region: "cn", modelId: model.slice("workbuddy-cn/".length) };
  }
  if (model.startsWith("workbuddy-intl/")) {
    return { region: "intl", modelId: model.slice("workbuddy-intl/".length) };
  }
  return { region: "", modelId: model };
}

async function handleResponses(request, response, body) {
  const { region, modelId } = regionAndModel(body);
  if (!region || !REGIONS.includes(region)) {
    json(response, 404, {
      error: {
        code: "unknown_model",
        message: "WorkBuddy 模型标识必须以 workbuddy-cn/ 或 workbuddy-intl/ 开头",
      },
    });
    return;
  }
  if (!modelId) {
    json(response, 400, {
      error: { code: "invalid_request", message: "缺少 WorkBuddy 模型标识" },
    });
    return;
  }

  let models;
  try {
    models = await modelsFor(region);
  } catch (error) {
    json(response, 502, {
      error: {
        code: "workbuddy_catalog_error",
        message: "无法读取 WorkBuddy 模型目录，请确认已登录官方客户端",
      },
    });
    return;
  }
  const metadata = models.find((item) => item.id === modelId);
  if (!metadata) {
    json(response, 404, {
      error: { code: "unknown_model", message: `WorkBuddy 模型不存在：${modelId}` },
    });
    return;
  }

  let routed;
  let chatBody;
  try {
    routed = prepareRoutedRequest(body, modelId);
    chatBody = toChatRequest(routed);
  } catch (error) {
    json(response, 400, {
      error: {
        code: error.code || "invalid_request",
        message: error.message || "请求无法转换为 WorkBuddy 格式",
      },
    });
    return;
  }

  let upstream;
  try {
    upstream = await client.streamChat(region, chatBody, {
      modelMetadata: metadata,
      signal: response.signal,
    });
  } catch (error) {
    json(response, 502, {
      error: {
        code: error.code || "workbuddy_upstream_error",
        message: `WorkBuddy 请求失败：${error.code || error.message || "未知错误"}`,
      },
    });
    return;
  }
  if (!upstream.ok) {
    json(response, upstream.status, {
      error: {
        code: "workbuddy_upstream_error",
        message: `WorkBuddy 上游返回 HTTP ${upstream.status}`,
      },
    });
    return;
  }

  const events = toResponseEvents(upstream.body, {
    model: body.model,
    tools: routed.tools || [],
  });
  if (body.stream === false) {
    let final = null;
    for await (const item of events) {
      if (
        ["response.completed", "response.incomplete", "response.failed"].includes(
          item.event
        )
      ) {
        final = item.data.response;
      }
    }
    if (!final) {
      json(response, 502, {
        error: { code: "bridge_failure", message: "WorkBuddy 未返回完整响应" },
      });
      return;
    }
    json(response, 200, final);
    return;
  }

  response.writeHead(200, {
    "content-type": "text/event-stream",
    "cache-control": "no-cache",
    connection: "keep-alive",
  });
  for await (const item of events) {
    response.write(
      `event: ${item.event}\ndata: ${JSON.stringify(item.data)}\n\n`
    );
  }
  response.end();
}

const server = http.createServer(async (request, response) => {
  try {
    if (!validLoopbackHost(request)) {
      json(response, 403, { error: { code: "loopback_only" } });
      return;
    }
    const url = new URL(request.url, "http://127.0.0.1");
    const path = url.pathname;
    if (path === "/healthz" && request.method === "GET") {
      json(response, 200, { ok: true, service: "workbuddy-bridge" });
      return;
    }
    if (!authorized(request)) {
      json(response, 401, { error: { code: "authorization_required" } });
      return;
    }
    if (path === "/auth-check" && request.method === "GET") {
      json(response, 200, { ok: true });
      return;
    }
    if (path === "/models" && request.method === "GET") {
      const region = url.searchParams.get("region") || "cn";
      if (!REGIONS.includes(region)) {
        json(response, 400, { error: { code: "region_unavailable" } });
        return;
      }
      try {
        const models = await modelsFor(region);
        json(response, 200, { region, models });
      } catch (error) {
        json(response, 502, {
          error: {
            code: "workbuddy_catalog_error",
            message: "无法读取 WorkBuddy 模型目录",
          },
        });
      }
      return;
    }
    if (path === "/responses" && request.method === "POST") {
      const chunks = [];
      for await (const chunk of request) chunks.push(chunk);
      const body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
      await handleResponses(request, response, body);
      return;
    }
    if (path === "/shutdown" && request.method === "POST") {
      json(response, 200, { ok: true });
      setTimeout(() => process.exit(0), 50);
      return;
    }
    json(response, 404, { error: { code: "unknown_endpoint" } });
  } catch (error) {
    if (!response.headersSent) {
      json(response, 500, {
        error: {
          code: "bridge_failure",
          message: error && error.message ? error.message : "bridge failure",
        },
      });
    } else {
      response.end();
    }
  }
});

server.listen(PORT, "127.0.0.1", () => {
  const address = server.address();
  console.log(
    `SPAN_WB_BRIDGE_READY ${address.port} ${TOKEN ? createHash("sha256").update(TOKEN).digest("hex") : ""}`
  );
});
