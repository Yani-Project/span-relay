import json
import re
import shutil
import subprocess
import unittest
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
I18N_PATH = ROOT / "codex_model_manager" / "static" / "i18n.js"


class FrontendI18nTests(unittest.TestCase):
    def test_translation_catalogs_are_large_and_have_no_duplicate_keys(self):
        source = I18N_PATH.read_text(encoding="utf-8")
        for name, minimum in (("ZH_TW", 380), ("JA", 380), ("EN_EXTRA", 230)):
            start = source.index(f"const {name} = {{")
            end = source.index("\n  };", start)
            keys = re.findall(
                r'^\s*"((?:\\.|[^"\\])*)"\s*:',
                source[start:end],
                flags=re.MULTILINE,
            )
            duplicates = [
                key for key, count in Counter(keys).items() if count > 1
            ]
            self.assertGreaterEqual(len(keys), minimum, name)
            self.assertEqual(duplicates, [], name)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for JS catalogs")
    def test_static_and_literal_ui_strings_exist_in_every_language(self):
        script = r"""
const fs = require("fs");
const vm = require("vm");
const root = process.cwd();
const app = fs.readFileSync(
  root + "/codex_model_manager/static/app.js",
  "utf8"
);
const sandbox = {};
vm.runInNewContext(
  fs.readFileSync(root + "/codex_model_manager/static/i18n.js", "utf8"),
  { window: sandbox }
);
const original = app.match(/const I18N_EN = (\{[\s\S]*?\n  \});/);
const catalogs = {
  en: Object.assign(
    {},
    vm.runInNewContext("(" + original[1] + ")"),
    sandbox.SpanRelayI18n.enExtra || {}
  ),
  "zh-TW": sandbox.SpanRelayI18n.zhTW,
  ja: sandbox.SpanRelayI18n.ja,
};
const sources = new Set([
  "系统默认服务商",
  "启用或停用模型",
  "模型已自动关闭，请重置额度后重启检测",
]);
for (const pattern of [
  /\b(?:tr|tf)\("((?:\\.|[^"\\])*)"/g,
  /\btoast\("((?:\\.|[^"\\])*)"/g,
]) {
  for (const match of app.matchAll(pattern)) {
    try {
      sources.add(JSON.parse('"' + match[1] + '"'));
    } catch (_error) {}
  }
}
let html = fs
  .readFileSync(root + "/codex_model_manager/static/index.html", "utf8")
  .replace(/<script[\s\S]*?<\/script>/g, "");
for (const fragment of html.split(/<[^>]*>/g)) {
  const text = fragment.replace(/\s+/g, " ").trim();
  if (/[\u3400-\u9fff]/.test(text)) sources.add(text);
}
for (const match of html.matchAll(
  /(?:placeholder|title|aria-label)="([^"]*[\u3400-\u9fff][^"]*)"/g
)) {
  sources.add(match[1]);
}
for (const languageName of ["简体中文", "繁體中文", "English", "日本語"]) {
  sources.delete(languageName);
}
const missing = {};
for (const [language, catalog] of Object.entries(catalogs)) {
  missing[language] = [...sources].filter(
    (source) => !Object.prototype.hasOwnProperty.call(catalog, source)
  );
}
console.log(JSON.stringify({ count: sources.size, missing }));
"""
        completed = subprocess.run(
            ["node", "-e", script],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        result = json.loads(completed.stdout)
        self.assertGreater(result["count"], 180)
        for language, missing in result["missing"].items():
            self.assertEqual(missing, [], language)


if __name__ == "__main__":
    unittest.main()
