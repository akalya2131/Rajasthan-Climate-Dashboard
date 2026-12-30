
document.addEventListener("DOMContentLoaded", () => {

// About section scroll reveal

const aboutContent = document.querySelector(".about-content");

if (aboutContent) {
    aboutContent.classList.add("reveal-on-scroll");

    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        aboutContent.classList.add("is-visible");
    } else if ("IntersectionObserver" in window) {
        const aboutObserver = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        entry.target.classList.add("is-visible");
                        aboutObserver.unobserve(entry.target);
                    }
                });
            },
            { threshold: 0.2 }
        );

        aboutObserver.observe(aboutContent);
    } else {
        aboutContent.classList.add("is-visible");
    }
}


    // Play climate-card videos only when visible
    const cardVideos = document.querySelectorAll(".card-media video");

    if ("IntersectionObserver" in window) {
        const videoObserver = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    const video = entry.target;

                    if (entry.isIntersecting) {
                        video.play().catch(() => {});
                    } else {
                        video.pause();
                    }
                });
            },
            { threshold: 0.35 }
        );

        cardVideos.forEach((video) => {
            videoObserver.observe(video);
        });
    }

    // Respect reduced-motion preference
    const reducedMotion = window.matchMedia(
        "(prefers-reduced-motion: reduce)"
    ).matches;

    if (reducedMotion) {
        document.querySelectorAll("video").forEach((video) => {
            video.pause();
        });
    }

});
