const byId = (id) => document.getElementById(id);
const picker = byId("example");
let showJSON = false;

function display() {
  const item = examples[picker.selectedIndex];
  byId("filename").textContent = item.filename;
  byId("note").textContent = item.note;
  const input = byId("input");
  input.replaceChildren();
  for (const line of item.source.split("\n")) {
    const node = document.createElement(line.startsWith("@ai:") ? "b" : "span");
    node.textContent = line;
    if (input.childNodes.length) input.append("\n");
    input.append(node);
  }
  byId("json").setAttribute("aria-pressed", String(showJSON));
  byId("prose").setAttribute("aria-pressed", String(!showJSON));
  byId("output").textContent = showJSON
    ? JSON.stringify(item.instructions, null, 2)
    : item.prose;
}

examples.forEach((item) => picker.add(new Option(item.title)));
picker.addEventListener("change", display);
for (const button of document.querySelectorAll("#options button")) {
  button.onclick = () => {
    showJSON = button.id === "json";
    display();
  };
}
display();
picker.parentElement.hidden = false;
byId("fallback").remove();
for (const button of document.querySelectorAll("button[hidden]"))
  button.hidden = false;

for (const button of document.querySelectorAll("[data-copy]")) {
  const label = button.textContent;
  button.onclick = async () => {
    const target = byId(button.dataset.copy);
    try {
      await navigator.clipboard.writeText(target.textContent);
      button.textContent = button.dataset.copied;
    } catch {
      window.getSelection().selectAllChildren(target);
      button.textContent = button.dataset.selected;
    }
    setTimeout(() => {
      button.textContent = label;
    }, 1800);
  };
}
