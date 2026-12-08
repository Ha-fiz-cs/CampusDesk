const password = document.getElementById("password");
const toggle = document.getElementById("show-password");

toggle.hidden = false;
toggle.addEventListener("click", () => {
  const show = password.type === "password";
  password.type = show ? "text" : "password";
  toggle.textContent = show ? "Hide password" : "Show password";
});
