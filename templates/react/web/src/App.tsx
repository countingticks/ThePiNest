import { useCallback, useEffect, useState, type FormEvent } from "react";

import { ask, type Item } from "@/api";

const button = "h-11 cursor-pointer rounded-full bg-soft px-5 text-sm font-medium shadow-sm outline-none focus-visible:brightness-90";

export default function App() {
  const [items, setItems] = useState<Item[]>();
  const [text, setText] = useState("");
  const [problem, setProblem] = useState("");

  const run = useCallback(async (work?: () => Promise<unknown>) => {
    try {
      await work?.();
      setItems((await ask<{ items: Item[] }>("GET", "/api/items")).items);
      setProblem("");
      return true;
    } catch (error) {
      setProblem((error as Error).message);
      return false;
    }
  }, []);

  useEffect(() => {
    void run();
    // What others at home add shows up too.
    const timer = setInterval(() => document.hidden || void run(), 10_000);
    return () => clearInterval(timer);
  }, [run]);

  async function add(event: FormEvent) {
    event.preventDefault();
    if (await run(() => ask("POST", "/api/items", { text }))) setText("");
  }

  return (
    <main className="mx-auto max-w-160 px-4 py-12">
      <h1 className="mb-8 font-serif text-4xl font-medium">My app</h1>
      <form onSubmit={add}>
        <label htmlFor="text" className="mb-2 block font-medium">
          Add something
        </label>
        <div className="flex gap-2">
          <input
            id="text"
            value={text}
            onChange={(event) => setText(event.target.value)}
            maxLength={200}
            autoComplete="off"
            required
            className="h-11 min-w-0 flex-1 rounded-lg border border-line bg-field px-3 outline-none focus:border-ink"
          />
          <button className={button}>Add</button>
        </div>
      </form>
      <p role="status" className="min-h-6 py-3 text-quiet">
        {problem || (items?.length === 0 && "Nothing here yet.")}
      </p>
      <ul>
        {items?.map((item) => (
          <li key={item.id} className="flex items-center gap-2 border-t border-line py-3">
            <span className="min-w-0 flex-1 wrap-anywhere">{item.text}</span>
            <button className={button} onClick={() => run(() => ask("DELETE", `/api/items/${item.id}`))}>
              Delete
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}
