/* One sign-in page layout for both portals. <body data-portal="customer|staff"> decides the wording,
   the destination, and whether account creation is offered (customers only). */
(() => {
  const staff = PORTAL === "staff";
  const dest = staff ? "/staff/index.html" : "/index.html#new";
  const root = $("#auth");
  const okRole = (u) => (staff ? ["staff", "admin"].includes(u?.role) : u?.role === "customer");
  if (Auth.token && okRole(Auth.user)) return location.replace(dest);
  Auth.clear();

  let mode = "login";
  const side = h("aside", { class: "auth-brand" },
    logo("QuePrint"),
    h("h1", null, staff ? "Run the print queue" : "Print without the line"),
    h("p", null, staff
      ? "See incoming jobs in order, send them to the printer, and tell customers when their orders are ready."
      : "Upload your document, choose your options, and collect it when it is ready."));
  const card = h("section", { class: "auth-form" });

  function draw() {
    clear(card);
    const email = h("input", { id: "em", type: "email", required: true, autocomplete: staff ? "username" : "email" });
    const pw = h("input", { id: "pw", type: "password", required: true, minlength: mode === "register" ? 8 : null, autocomplete: mode === "login" ? "current-password" : "new-password" });
    const name = h("input", { id: "nm", required: true, minlength: 2, autocomplete: "name" });
    const err = h("p", { class: "small", style: "color:var(--magenta);min-height:1.2em", role: "alert" });
    const btn = h("button", { class: "btn primary", type: "submit" }, mode === "login" ? "Sign in" : "Create account");
    const form = h("form", { class: "stack", onsubmit: (e) => {
      e.preventDefault(); err.textContent = "";
      busy(btn, "Please wait", async () => {
        try {
          const r = mode === "login"
            ? await api("/auth/login", { method: "POST", body: { email: email.value, password: pw.value, portal: PORTAL } })
            : await api("/auth/register", { method: "POST", body: { email: email.value, password: pw.value, full_name: name.value } });
          if (!okRole(r.user)) throw new Error("This account cannot sign in here.");
          Auth.set(r.token, r.user);
          location.replace(dest);
        } catch (x) { err.textContent = x.message; }
      });
    } },
      mode === "register" && field("Full name", name),
      field("Email", email),
      field("Password", pw, mode === "register" ? "At least 8 characters." : null),
      err, btn);
    card.append(
      h("h2", null, staff ? "Staff sign in" : mode === "login" ? "Sign in" : "Create your account"),
      h("p", { class: "muted" }, staff ? "Use the account your shop admin created for you." : mode === "login" ? "Sign in to send documents and track your orders." : "Takes a minute. You can track every order and get an alert when it is ready."),
      form,
      !staff && h("p", { class: "small" }, mode === "login" ? "New here? " : "Already registered? ",
        h("button", { class: "link", type: "button", onclick: () => { mode = mode === "login" ? "register" : "login"; draw(); } }, mode === "login" ? "Create an account" : "Sign in")),
      h("p", { class: "small muted" }, staff ? "Not staff? " : "Shop staff? ",
        h("a", { href: staff ? "/login.html" : "/staff/login.html" }, staff ? "Customer sign in" : "Staff sign in")),
      !staff && h("p", { class: "small" }, h("a", { href: "/index.html#queue" }, "See the live queue"), " or ", h("a", { href: "/index.html#track" }, "track an order"), " without signing in."));
    email.focus();
  }
  put(root, h("div", { class: "auth-page" }, side, h("div", { class: "auth-side" }, card)));
  draw();
})();
