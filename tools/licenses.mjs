import { appendFile, readFile } from "node:fs/promises";
import path from "node:path";

// Vite lists the bundled JavaScript itself. These end up in the CSS or were copied into the source, so it doesn't see them.
const OTHERS = ["@fontsource-variable/geist", "@fontsource-variable/source-serif-4", "tailwindcss"];
// The package leaves this out. It's in the font's own license file.
const NOTICES = { "@fontsource-variable/source-serif-4": "Copyright 2014 The Source Serif 4 Project Authors (https://github.com/adobe-fonts/source-serif)\n\n" };
const SHADCN = `MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
`;

/** Writes dist/licenses.md, with the license of everything that's in a built page. */
export function licenses() {
  let root = "";
  return {
    name: "licenses",
    apply: "build",
    config: () => ({ build: { license: { fileName: "licenses.md" } } }),
    configResolved: (config) => {
      root = config.root;
    },
    writeBundle: {
      order: "post",
      sequential: true,
      async handler({ dir }) {
        let text = "";
        for (const name of OTHERS) {
          const folder = path.join(root, "node_modules", name);
          const { version, license } = JSON.parse(await readFile(path.join(folder, "package.json"), "utf8"));
          text += `\n## ${name} - ${version} (${license})\n\n${NOTICES[name] ?? ""}${(await readFile(path.join(folder, "LICENSE"), "utf8")).trim()}\n`;
        }
        await appendFile(path.join(dir, "licenses.md"), `${text}\n## shadcn/ui (MIT)\n\n${SHADCN}`);
      },
    },
  };
}
