
document.querySelectorAll("[data-auth-form]").forEach(form => {
    const email = form.querySelector('[name="email"]');
    const password = form.querySelector('[name="password"]');
    const name = form.querySelector('[name="name"]');
    const message = form.querySelector("#formMessage");

    function showError(field, text) {
        const error = form.querySelector("#" + field.id + "Error");
        if (error) error.textContent = text;
        field.setAttribute("aria-invalid", text ? "true" : "false");
    }

    form.querySelectorAll(".toggle-password").forEach(button => {
        button.addEventListener("click", () => {
            const input = button.parentElement.querySelector("input");
            const visible = input.type === "password";

            input.type = visible ? "text" : "password";
            button.innerHTML = visible
                ? '<i class="fa-solid fa-eye-slash"></i>'
                : '<i class="fa-solid fa-eye"></i>';

            button.setAttribute("aria-pressed", String(visible));
            button.setAttribute(
                "aria-label",
                visible ? "Hide password" : "Show password"
            );
        });
    });

    form.addEventListener("submit", async event => {
        event.preventDefault();

        message.textContent = "";

        form.querySelectorAll(".field-error").forEach(e => {
            e.textContent = "";
        });

        let valid = true;
        const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

        if (name && !name.value.trim()) {
            showError(name, "Full name is required.");
            valid = false;
        }

        if (!email.value.trim()) {
            showError(email, "Email is required.");
            valid = false;
        } else if (!emailPattern.test(email.value.trim())) {
            showError(email, "Enter a valid email address.");
            valid = false;
        }

        if (!password.value) {
            showError(password, "Password is required.");
            valid = false;
        } else if (
            password.value.length < 8 ||
            password.value.length > 72
        ) {
            showError(password, "Password must be 8–72 characters.");
            valid = false;
        }

        if (!valid) return;

        const endpoint = form.dataset.authBase;
        const action = form.dataset.authForm;
        const button = form.querySelector('[type="submit"]');

        const payload = {
            email: email.value.trim(),
            password: password.value
        };

        if (name) payload.name = name.value.trim();

        button.disabled = true;
        button.textContent = "Please wait...";

        try {
            const response = await fetch(`${endpoint}/${action}`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify(payload)
            });

            const data = await response.json();

            if (response.ok) {
                if (action === "register") {
                    window.location.assign("/login?registered=1");
                } else if (data.redirect) {
                    window.location.assign(data.redirect);
                } else {
                    message.textContent = "Invalid server response.";
                }
            } else if (response.status === 409) {
                showError(email, data.detail || "Email already exists.");
            } else if (response.status === 422) {
                const detail = data.detail;

                if (Array.isArray(detail)) {
                    const field = detail.at(-1)?.loc?.at(-1);
                    const input = form.querySelector(`[name="${field}"]`);

                    if (input) {
                        showError(input, detail.at(-1).msg);
                    } else {
                        message.textContent = "Please check your information.";
                    }
                } else {
                    message.textContent = detail || "Please check your information.";
                }
            } else if (response.status === 401) {
                message.textContent = data.detail || "Invalid email or password.";
            } else {
                message.textContent =
                    data.detail || "Something went wrong. Please try again.";
            }

        } catch (error) {
            message.textContent =
                "Unable to connect to the server. Please try again.";
        } finally {
            button.disabled = false;
            button.textContent =
                action === "login" ? "Sign In →" : "Create Account →";
        }
    });
});
