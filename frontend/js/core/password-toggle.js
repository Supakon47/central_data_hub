// A "show / hide" button inside every password field, so staff can check what they typed.

const SHOW = "แสดง";
const HIDE = "ซ่อน";

function setVisible(input, button, visible) {
  input.type = visible ? "text" : "password";
  button.textContent = visible ? HIDE : SHOW;
  button.setAttribute("aria-pressed", String(visible));
  button.setAttribute("aria-label", visible ? "ซ่อนรหัสผ่าน" : "แสดงรหัสผ่าน");
}

function addToggle(input) {
  const wrapper = document.createElement("span");
  wrapper.className = "password-field";
  input.replaceWith(wrapper);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "password-toggle";
  wrapper.append(input, button);
  setVisible(input, button, false);
  button.addEventListener("click", () => {
    setVisible(input, button, input.type === "password");
    input.focus();
  });
  // Hide again whenever the form is cleared or sent, so a typed password is not left on screen.
  const hide = () => setVisible(input, button, false);
  input.form?.addEventListener("reset", hide);
  input.form?.addEventListener("submit", hide);
}

export function addPasswordToggles(root = document) {
  root.querySelectorAll("input[type='password']:not([data-password-toggle])").forEach((input) => {
    input.dataset.passwordToggle = "";
    addToggle(input);
  });
}
