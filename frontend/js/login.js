
/* Customer email verification and shared customer/staff sign-in. */
(() => {
  const staff = PORTAL === "staff";
  const dest = staff ? "/staff/index.html" : "/index.html#new";
  const root = $("#auth");
  const okRole = (u) => (staff
    ? ["staff", "admin"].includes(u?.role)
    : u?.role === "customer");

  if (Auth.token && okRole(Auth.user)) return location.replace(dest);
  Auth.clear();

  let mode = "login";
  let pendingEmail = "";
  let resetEmail = "";

  const side = h("aside", { class: "auth-brand" },
    logo("QuePrint"),
    h("h1", null, staff ? "Run the print queue" : "Print without the line"),
    h("p", null, staff
      ? "See incoming jobs in order, send them to the printer, and tell customers when their orders are ready."
      : "Upload your document, choose your options, and collect it when it is ready."));

  const card = h("section", { class: "auth-form" });

  function showMessage(err, message) {
    err.textContent = message || "";
  }

  function drawVerification() {
    clear(card);

    const code = h("input", {
      id: "verification-code",
      type: "text",
      inputmode: "numeric",
      autocomplete: "one-time-code",
      maxlength: 6,
      minlength: 6,
      pattern: "[0-9]{6}",
      required: true,
    });

    const err = h("p", {
      class: "small",
      style: "color:var(--magenta);min-height:1.2em",
      role: "alert",
    });

    const verifyBtn = h("button", {
      class: "btn primary",
      type: "submit",
    }, "Verify email");

    const form = h("form", {
      class: "stack",
      onsubmit: (e) => {
        e.preventDefault();
        err.textContent = "";

        busy(verifyBtn, "Verifying", async () => {
          try {
            const r = await api("/auth/verify", {
              method: "POST",
              body: {
                email: pendingEmail,
                code: code.value.trim(),
              },
            });

            if (!okRole(r.user)) {
              throw new Error("This account cannot sign in here.");
            }

            Auth.set(r.token, r.user);
            location.replace(dest);
          } catch (x) {
            showMessage(err, x.message);
          }
        });
      },
    },
      field("6-digit verification code", code),
      h("p", { class: "small muted" },
        "Enter the code sent to ", pendingEmail,
        ". It expires in 10 minutes."),
      err,
      verifyBtn);

    const resendBtn = h("button", {
      class: "btn",
      type: "button",
      onclick: () => {
        err.textContent = "";

        busy(resendBtn, "Sending", async () => {
          try {
            const r = await api("/auth/resend-verification", {
              method: "POST",
              body: { email: pendingEmail },
            });
            showMessage(err, r.message);
          } catch (x) {
            showMessage(err, x.message);
          }
        });
      },
    }, "Resend code");

    card.append(
      h("h2", null, "Verify your email"),
      h("p", { class: "muted" },
        "Check your inbox for your QuePrint verification code."),
      form,
      resendBtn,
      h("p", { class: "small" },
        h("button", {
          class: "link",
          type: "button",
          onclick: () => {
            mode = "login";
            pendingEmail = "";
            draw();
          },
        }, "Back to sign in")),
    );

    code.focus();
  }


  function drawPasswordResetRequest() {
    clear(card);
    const email = h("input", { type: "email", required: true, autocomplete: "email", value: resetEmail });
    const err = h("p", { class: "small", style: "color:var(--magenta);min-height:1.2em", role: "alert" });
    const btn = h("button", { class: "btn primary", type: "submit" }, "Send reset code");
    const form = h("form", {
      class: "stack",
      onsubmit: (e) => {
        e.preventDefault();
        busy(btn, "Sending", async () => {
          try {
            resetEmail = email.value.trim().toLowerCase();
            const r = await api("/auth/password-reset/request", { method: "POST", body: { email: resetEmail } });
            err.textContent = r.message || "If an active QuePrint account exists, a reset code will be sent.";
            drawPasswordResetConfirm();
          } catch (x) { err.textContent = x.message; }
        });
      },
    }, field("Email", email), err, btn);
    card.append(
      h("h2", null, "Reset your password"),
      h("p", { class: "muted" }, staff
        ? "Enter the email address associated with your QuePrint staff or admin account."
        : "Enter the email address associated with your QuePrint customer account."),
      form,
      h("p", { class: "small" }, h("button", { class: "link", type: "button", onclick: () => draw() }, "Back to sign in")),
    );
    email.focus();
  }

  function drawPasswordResetConfirm() {
    clear(card);
    const code = h("input", { type: "text", inputmode: "numeric", autocomplete: "one-time-code", maxlength: 6, minlength: 6, pattern: "[0-9]{6}", required: true });
    const password = h("input", { type: "password", autocomplete: "new-password", minlength: 8, maxlength: 128, required: true });
    const confirm = h("input", { type: "password", autocomplete: "new-password", minlength: 8, maxlength: 128, required: true });
    const err = h("p", { class: "small", style: "color:var(--magenta);min-height:1.2em", role: "alert" });
    const btn = h("button", { class: "btn primary", type: "submit" }, "Reset password");
    const form = h("form", {
      class: "stack",
      onsubmit: (e) => {
        e.preventDefault();
        err.textContent = "";
        if (password.value !== confirm.value) { err.textContent = "The passwords do not match."; return; }
        busy(btn, "Resetting", async () => {
          try {
            const r = await api("/auth/password-reset/confirm", {
              method: "POST",
              body: { email: resetEmail, code: code.value.trim(), new_password: password.value },
            });
            mode = "login";
            draw();
            const notice = h("p", { class: "small", style: "color:var(--cyan)", role: "status" }, r.message);
            card.append(notice);
          } catch (x) { err.textContent = x.message; }
        });
      },
    },
      h("p", { class: "small muted" }, "Enter the 6-digit code sent to ", resetEmail, ". It expires in 10 minutes."),
      field("Reset code", code),
      field("New password", password, "At least 8 characters."),
      field("Confirm new password", confirm),
      err, btn,
    );
    card.append(
      h("h2", null, "Choose a new password"),
      form,
      h("p", { class: "small" }, h("button", { class: "link", type: "button", onclick: drawPasswordResetRequest }, "Request another code")),
      h("p", { class: "small" }, h("button", { class: "link", type: "button", onclick: () => draw() }, "Back to sign in")),
    );
    code.focus();
  }

  function draw() {
    clear(card);

    const email = h("input", {
      id: "em",
      type: "email",
      required: true,
      autocomplete: staff ? "username" : "email",
    });

    const pw = h("input", {
      id: "pw",
      type: "password",
      required: true,
      minlength: mode === "register" ? 8 : null,
      autocomplete: mode === "login" ? "current-password" : "new-password",
    });

    const name = h("input", {
      id: "nm",
      required: true,
      minlength: 2,
      autocomplete: "name",
    });

    const err = h("p", {
      class: "small",
      style: "color:var(--magenta);min-height:1.2em",
      role: "alert",
    });

    const btn = h("button", {
      class: "btn primary",
      type: "submit",
    }, mode === "login" ? "Sign in" : "Create account");

    const form = h("form", {
      class: "stack",
      onsubmit: (e) => {
        e.preventDefault();
        err.textContent = "";

        busy(btn, "Please wait", async () => {
          try {
            if (mode === "login") {
              const r = await api("/auth/login", {
                method: "POST",
                body: {
                  email: email.value,
                  password: pw.value,
                  portal: PORTAL,
                },
              });

              if (!okRole(r.user)) {
                throw new Error("This account cannot sign in here.");
              }

              Auth.set(r.token, r.user);
              location.replace(dest);
              return;
            }

            const r = await api("/auth/register", {
              method: "POST",
              body: {
                email: email.value,
                password: pw.value,
                full_name: name.value,
              },
            });

            pendingEmail = r.email || email.value.trim().toLowerCase();
            drawVerification();
          } catch (x) {
            showMessage(err, x.message);
          }
        });
      },
    },
      mode === "register" && field("Full name", name),
      field("Email", email),
      field("Password", pw,
        mode === "register" ? "At least 8 characters." : null),
      err,
      btn);

    card.append(
      h("h2", null,
        staff ? "Staff sign in"
          : mode === "login" ? "Sign in" : "Create your account"),
      h("p", { class: "muted" },
        staff
          ? "Use the account your shop admin created for you."
          : mode === "login"
            ? "Sign in to send documents and track your orders."
            : "Create an account and verify your email to get started."),
      form,
      mode === "login" && h("p", { class: "small" },
        h("button", { class: "link", type: "button", onclick: drawPasswordResetRequest }, "Forgot password?")),
      !staff && h("p", { class: "small" },
        mode === "login" ? "New here? " : "Already registered? ",
        h("button", {
          class: "link",
          type: "button",
          onclick: () => {
            mode = mode === "login" ? "register" : "login";
            draw();
          },
        }, mode === "login" ? "Create an account" : "Sign in")),
      h("p", { class: "small muted" },
        staff ? "Not staff? " : "Shop staff? ",
        h("a", {
          href: staff ? "/login.html" : "/staff/login.html",
        }, staff ? "Customer sign in" : "Staff sign in")),
      !staff && h("p", { class: "small" },
        h("a", { href: "/index.html#queue" }, "See the live queue"),
        " or ",
        h("a", { href: "/index.html#track" }, "track an order"),
        " without signing in."),
    );

    email.focus();
  }

  put(root,
    h("div", { class: "auth-page" },
      side,
      h("div", { class: "auth-side" }, card)));

  draw();
})();
