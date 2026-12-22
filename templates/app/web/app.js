const form = document.querySelector("form")
const field = document.querySelector("#text")
const message = document.querySelector("#message")
const list = document.querySelector("ul")

async function ask(method, path, body) {
  const answer = await fetch(path, { method, body: body && JSON.stringify(body) }).catch(() => null)
  const data = await answer?.json().catch(() => null)
  if (!answer?.ok) throw new Error(data?.error ?? "Can't reach the app right now.")
  return data
}

function row(item) {
  const text = document.createElement("span")
  text.textContent = item.text // never innerHTML with what people typed
  const remove = document.createElement("button")
  remove.textContent = "Delete"
  remove.onclick = () => run(() => ask("DELETE", `/api/items/${item.id}`))
  const line = document.createElement("li")
  line.append(text, remove)
  return line
}

async function run(work) {
  try {
    await work?.()
    const { items } = await ask("GET", "/api/items")
    list.replaceChildren(...items.map(row))
    message.textContent = items.length ? "" : "Nothing here yet."
    return true
  } catch (error) {
    message.textContent = error.message
    return false
  }
}

form.onsubmit = async (event) => {
  event.preventDefault()
  if (await run(() => ask("POST", "/api/items", { text: field.value }))) field.value = ""
}

run()
setInterval(() => document.hidden || run(), 10_000) // what others at home add shows up too
