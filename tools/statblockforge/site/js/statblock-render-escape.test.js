const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

// Section descriptions are rendered with .html(). [MON] puts the monster's name into them,
// so the name must be escaped after the tag is replaced, not before.
const source = fs.readFileSync(path.join(__dirname, "statblock-script.js"), "utf8");
const start = source.indexOf("function ReplaceTags(desc) {");
const end = source.indexOf("\nfunction ", start + 1);
assert.ok(start >= 0 && end > start);

const fields = ["legendariesDescription", "mythicDescription", "lairDescription",
    "lairDescriptionEnd", "regionalDescription", "regionalDescriptionEnd"];
const name = "<img src=x onerror=alert(1)>";
const mon = { name, shortName: "", pluralName: "" };
for (const field of fields) mon[field] = "The [MON] and the [MONS] act.";

const context = {
    mon,
    data: { statNames: [] },
    StringFunctions: { RemoveHtmlTags: (value) => String(value ?? "").replace(/</g, "&lt;") },
};
vm.runInNewContext(source.slice(start, end), context);

for (const field of fields) {
    const call = source.match(new RegExp("StringFunctions\\.FormatString\\(([^;]*?\\(mon\\." + field + "\\)\\))"));
    assert.ok(call, field + " is rendered");
    const html = vm.runInNewContext(call[1], context);
    assert.ok(!html.includes("<"), field + " escapes the monster name: " + html);
    assert.ok(html.includes("&lt;img"), field + " still shows the name");
}
console.log("ok section descriptions escape [MON] names");
