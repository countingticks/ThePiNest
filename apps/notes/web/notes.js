const list = document.querySelector("#notes")
const message = document.querySelector("#message")
const form = document.querySelector("#new")
const field = document.querySelector("#text")
const EMPTY = "Nothing here yet."
let notes = null
let shown = ""
let open = null // what's being changed or deleted: { id, version, text } or { id, version, sure: true }

async function ask(method, path, body) {
  let answer
  try {
    answer = await fetch(path, { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) })
  } catch {
    throw new Error("Can't reach the notes right now.")
  }
  const data = await answer.json().catch(() => ({}))
  if (!answer.ok) throw new Error(data.error ?? "Can't reach the notes right now.")
  return data
}

function make(tag, props, ...children) {
  const element = Object.assign(document.createElement(tag), props)
  element.append(...children)
  return element
}

function button(text, onclick, className = "") {
  return make("button", { type: "button", textContent: text, onclick, className })
}

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" })

function row(note) {
  if (open?.id === note.id && !open.sure) {
    const text = make("textarea", { value: open.text, rows: 6, maxLength: 20000, ariaLabel: "Change this note" })
    text.oninput = () => { open.text = text.value }
    const save = () => change(() => ask("PUT", `/api/notes/${note.id}`, { text: open.text, version: open.version }))
    return make("li", {}, text, make("div", { className: "row" }, button("Save", save, "main"), button("Cancel", close)))
  }
  const sure = open?.id === note.id
  const buttons = sure
    ? [button("Delete it", () => change(() => ask("DELETE", `/api/notes/${note.id}`, { version: open.version })), "main"), button("Keep it", close)]
    : [button("Change", () => show({ id: note.id, version: note.version, text: note.text })),
       button("Delete", () => show({ id: note.id, version: note.version, sure: true }))]
  const time = new Date(note.changed * 1000)
  return make("li", {}, make("p", { textContent: note.text }),
    make("div", { className: "row" }, make("time", { dateTime: time.toISOString(), textContent: when.format(time) }), ...buttons))
}

function draw() {
  list.replaceChildren(...notes.map(row))
  shown = JSON.stringify(notes)
}

function show(what) {
  open = what
  draw()
  list.querySelector("textarea, button.main")?.focus()
}

function close() {
  open = null
  message.textContent = ""
  draw()
}

async function change(work) {
  try {
    await work()
    open = null
    message.textContent = ""
  } catch (error) {
    message.textContent = error.message
    return false
  }
  await load()
  return true
}

async function load() {
  try {
    notes = (await ask("GET", "/api/notes")).notes
  } catch (error) {
    message.textContent = error.message
    return
  }
  if (message.textContent.startsWith("Can't reach")) message.textContent = ""
  // What someone is typing stays, and so does the place on the page when nothing changed.
  if (!open && JSON.stringify(notes) !== shown) draw()
  if (!open && !notes.length) message.textContent = EMPTY
  else if (message.textContent === EMPTY) message.textContent = ""
}

form.onsubmit = async (event) => {
  event.preventDefault()
  const add = form.querySelector("button")
  add.disabled = true
  if (await change(() => ask("POST", "/api/notes", { text: field.value }))) field.value = ""
  add.disabled = false
}

load()
setInterval(() => document.hidden || load(), 10_000)
