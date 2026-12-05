
    const elements = [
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
    ];

    if (mode === "login") {
      elements.push(
        h("p", { class: "small" },
          h("button", {
            class: "link",
            type: "button",
            onclick: drawPasswordResetRequest,
          }, "Forgot password?"))
      );
    }

    if (!staff) {
      elements.push(
        h("p", { class: "small" },
          mode === "login" ? "New here? " : "Already registered? ",
          h("button", {
            class: "link",
            type: "button",
            onclick: () => {
              mode = mode === "login" ? "register" : "login";
              draw();
            },
          }, mode === "login" ? "Create an account" : "Sign in")),

        h("p", { class: "small" },
          h("a", { href: "/index.html#queue" }, "See the live queue"),
          " or ",
          h("a", { href: "/index.html#track" }, "track an order"),
          " without signing in.")
      );
    }

    elements.push(
      h("p", { class: "small muted" },
        staff ? "Not staff? " : "Shop staff? ",
        h("a", {
          href: staff ? "/login.html" : "/staff/login.html",
        }, staff ? "Customer sign in" : "Staff sign in"))
    );

    card.append(...elements);
