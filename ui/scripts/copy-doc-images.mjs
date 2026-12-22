// The FAQ page is docs/FAQ.md, whose pictures are the repository's images/ (the old app serves them at /images/).
// Before a build, each picture the FAQ names is copied into public/images, so /images/<name> resolves here too.
import { copyFileSync, mkdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ui = join(dirname(fileURLToPath(import.meta.url)), "..");
const faq = readFileSync(join(ui, "..", "docs", "FAQ.md"), "utf8");
const names = [...faq.matchAll(/\]\(\/images\/([^)\s]+)\)/g)].map((m) => m[1]);
mkdirSync(join(ui, "public", "images"), { recursive: true });
for (const name of new Set(names)) copyFileSync(join(ui, "..", "images", name), join(ui, "public", "images", name));
console.log(`copied ${new Set(names).size} FAQ pictures into public/images`);
