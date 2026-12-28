/* MamaMate shared front-end helpers. */

document.addEventListener("DOMContentLoaded", function () {

    // --- Profile dropdown (topbar) ---
    const profileBtn = document.getElementById("profileBtn");
    const profileMenu = document.getElementById("profileMenu");

    if (profileBtn && profileMenu) {
        profileBtn.addEventListener("click", function (e) {
            e.stopPropagation();
            profileMenu.classList.toggle("hidden");
        });

        document.addEventListener("click", function (e) {
            if (!profileBtn.contains(e.target) && !profileMenu.contains(e.target)) {
                profileMenu.classList.add("hidden");
            }
        });
    }

    // --- Close header <details> menus on outside click ---
    document.querySelectorAll("details.lp-menu").forEach(function (menu) {
        document.addEventListener("click", function (e) {
            if (menu.open && !menu.contains(e.target)) {
                menu.open = false;
            }
        });
        menu.addEventListener("keydown", function (e) {
            if (e.key === "Escape") {
                menu.open = false;
            }
        });
    });

    // --- Show / hide password buttons on auth forms ---
    document.querySelectorAll("[data-password-toggle]").forEach(function (button) {
        const input = document.getElementById(button.dataset.passwordToggle);
        if (!input) return;

        button.addEventListener("click", function () {
            const hidden = input.type === "password";
            input.type = hidden ? "text" : "password";
            button.setAttribute("aria-pressed", hidden ? "true" : "false");
            const icon = button.querySelector("[data-lucide]");
            if (icon) {
                icon.setAttribute("data-lucide", hidden ? "eye-off" : "eye");
                if (window.lucide) { lucide.createIcons(); }
            }
        });
    });

    // --- Password strength meter on register ---
    const passwordInput = document.getElementById("id_password1");
    const strengthBar = document.getElementById("strengthBar");
    const strengthText = document.getElementById("strengthText");

    if (passwordInput && strengthBar && strengthText) {
        passwordInput.addEventListener("input", function () {
            const value = passwordInput.value;
            let score = 0;
            if (value.length >= 8) score++;
            if (/[A-Z]/.test(value)) score++;
            if (/[a-z]/.test(value)) score++;
            if (/[0-9]/.test(value)) score++;
            if (/[^A-Za-z0-9]/.test(value)) score++;

            const levels = [
                { width: "20%", label: "Weak", color: "#c65a6e" },
                { width: "40%", label: "Fair", color: "#d08a4a" },
                { width: "60%", label: "Good", color: "#c9a24a" },
                { width: "80%", label: "Strong", color: "#7c9a6a" },
                { width: "100%", label: "Excellent", color: "#c62d56" },
            ];
            const level = levels[Math.min(Math.max(score - 1, 0), 4)];
            strengthBar.style.width = level.width;
            strengthBar.style.backgroundColor = level.color;
            strengthText.textContent = level.label;
        });
    }
});
