document.addEventListener("DOMContentLoaded", () => {
    const menuToggle = document.getElementById("menu-toggle");
    const navigationMenu = document.getElementById("navigation-menu");

    if (!menuToggle || !navigationMenu) return;

    // Control the website navigation menu on all pages.
    const menuLinks = navigationMenu.querySelectorAll("a");

    function openMenu() {
        navigationMenu.inert = false;
        navigationMenu.setAttribute("aria-hidden", "false");
        navigationMenu.classList.add("open");
        menuToggle.classList.add("active");
        menuToggle.setAttribute("aria-expanded", "true");
        menuToggle.setAttribute("aria-label", "Close navigation menu");
        menuLinks[0]?.focus();
    }

    function closeMenu(returnFocus = false) {
        navigationMenu.classList.remove("open");
        menuToggle.classList.remove("active");
        menuToggle.setAttribute("aria-expanded", "false");
        menuToggle.setAttribute("aria-label", "Open navigation menu");
        navigationMenu.setAttribute("aria-hidden", "true");
        navigationMenu.inert = true;

        if (returnFocus) {
            menuToggle.focus();
        }
    }

    menuToggle.addEventListener("click", () => {
        const isOpen = menuToggle.getAttribute("aria-expanded") === "true";

        if (isOpen) {
            closeMenu(true);
        } else {
            openMenu();
        }
    });

    menuLinks.forEach((link) => {
        link.addEventListener("click", () => closeMenu());
    });

    document.addEventListener("click", (event) => {
        const isOpen = menuToggle.getAttribute("aria-expanded") === "true";

        if (
            isOpen &&
            !navigationMenu.contains(event.target) &&
            !menuToggle.contains(event.target)
        ) {
            closeMenu();
        }
    });

    document.addEventListener("keydown", (event) => {
        const isOpen = menuToggle.getAttribute("aria-expanded") === "true";

        if (isOpen && event.key === "Escape") {
            closeMenu(true);
        }
    });
});