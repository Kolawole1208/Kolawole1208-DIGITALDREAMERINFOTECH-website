const apiOrigin = `${window.location.protocol}//${window.location.hostname}:8000`;
const apiRoot = `${apiOrigin}/api/v1`;

const authMessage = document.getElementById("authMessage");
const loginForm = document.getElementById("loginForm");
const registerForm = document.getElementById("registerForm");
const loginTab = document.getElementById("showLogin");
const registerTab = document.getElementById("showRegister");
const authTitle = document.getElementById("authTitle");

function showAuthMessage(message, success = false) {
  authMessage.textContent = message;
  authMessage.classList.toggle("success", success);
}

function setAuthMode(mode) {
  const isLogin = mode === "login";
  loginForm.hidden = !isLogin;
  registerForm.hidden = isLogin;
  loginTab.classList.toggle("is-active", isLogin);
  registerTab.classList.toggle("is-active", !isLogin);
  loginTab.setAttribute("aria-selected", String(isLogin));
  registerTab.setAttribute("aria-selected", String(!isLogin));
  authTitle.textContent = isLogin ? "Welcome back" : "Create your account";
  showAuthMessage("");
}

async function readJson(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

function apiErrorMessage(data, fallback) {
  if (typeof data.detail === "string") return data.detail;
  for (const [field, errors] of Object.entries(data)) {
    const message = Array.isArray(errors) ? errors.join(" ") : String(errors);
    if (message) return `${field}: ${message}`;
  }
  return fallback;
}

async function apiRequest(path, { method = "GET", body, csrfToken } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (csrfToken) headers["X-CSRFToken"] = csrfToken;

  const response = await fetch(`${apiRoot}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await readJson(response);
  if (!response.ok) {
    const error = new Error(apiErrorMessage(data, "The request could not be completed."));
    error.status = response.status;
    throw error;
  }
  return data;
}

function portalForRole(role) {
  if (role === "customer") return "customer-portal.html";
  if (role === "student") return "student-portal.html";
  if (role === "instructor") return "instructor-portal.html";
  if (role === "staff") return "staff-portal.html";
  if (role === "administrator") return `${apiOrigin}/admin/`;
  return "";
}

async function redirectIfSignedIn() {
  try {
    const data = await apiRequest("/auth/me/");
    const destination = portalForRole(data.role);
    if (destination) window.location.replace(destination);
  } catch (error) {
    if (error.status !== 403) {
      showAuthMessage("The account service is currently unavailable. Please try again.");
    }
  }
}

loginTab.addEventListener("click", () => setAuthMode("login"));
registerTab.addEventListener("click", () => setAuthMode("register"));

loginForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!loginForm.reportValidity()) return;

  const submitButton = loginForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  showAuthMessage("");
  try {
    const csrf = await apiRequest("/auth/csrf/");
    const formData = new FormData(loginForm);
    const identifier = String(formData.get("identifier")).trim();
    const credentials = {
      password: formData.get("password"),
      ...(identifier.includes("@") ? { email: identifier } : { username: identifier })
    };
    const result = await apiRequest("/auth/login/", {
      method: "POST",
      body: credentials,
      csrfToken: csrf.csrfToken
    });
    const destination = portalForRole(result.user.role);
    if (!destination) {
      showAuthMessage("This account role does not have a portal. Contact an administrator for access.");
      return;
    }
    window.location.assign(destination);
  } catch (error) {
    showAuthMessage(error.status >= 500
      ? "The account service is unavailable. Please try again shortly."
      : error.message);
  } finally {
    submitButton.disabled = false;
  }
});

registerForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!registerForm.reportValidity()) return;

  const submitButton = registerForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  showAuthMessage("");
  try {
    const formData = new FormData(registerForm);
    const result = await apiRequest("/auth/register/", {
      method: "POST",
      body: Object.fromEntries(formData.entries())
    });
    const email = String(formData.get("email"));
    registerForm.reset();
    loginForm.elements.identifier.value = email;
    setAuthMode("login");
    showAuthMessage(result.message || "Account created. You can now sign in.", true);
  } catch (error) {
    showAuthMessage(error.status >= 500
      ? "The account service is unavailable. Please try again shortly."
      : error.message);
  } finally {
    submitButton.disabled = false;
  }
});

const query = new URLSearchParams(window.location.search);
if (query.has("expired")) {
  showAuthMessage("Your session has ended. Sign in again to continue.");
} else if (query.has("unavailable")) {
  showAuthMessage("A portal for this account role is not available yet.");
}
redirectIfSignedIn();
