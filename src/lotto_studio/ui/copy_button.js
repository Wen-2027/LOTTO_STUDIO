// Puts one text the page already shows on the clipboard, on a press. Nothing else is read,
// and nothing goes back to the server.
export default function (component) {
  const { data, parentElement } = component;
  const button = parentElement.querySelector("button");
  const status = parentElement.querySelector("p");
  status.textContent = "";
  button.onclick = () => {
    const failed = () => {
      status.textContent = "複製失敗：請長按下方文字，選取後複製。";
    };
    try { // navigator.clipboard is missing outside https and localhost
      navigator.clipboard.writeText(data.text).then(
        () => { status.textContent = "已複製"; }, failed);
    } catch {
      failed();
    }
  };
}
