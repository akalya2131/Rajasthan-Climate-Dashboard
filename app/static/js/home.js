
document.addEventListener("DOMContentLoaded", () => {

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
