"use strict";
// Node 22+ treats `node --test <dir>` as a module path, so this entry loads every suite in the folder.
require("node:fs").readdirSync(__dirname).filter(f => f.endsWith(".test.js")).sort().forEach(f => require("./" + f));
