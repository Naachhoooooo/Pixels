export function initGestures(mediaWrapper, onPrev, onNext) {
    let touchStartX = 0;
    let touchStartY = 0;
    let currentDeltaX = 0;
    let isSwiping = false;
    const SWIPE_THRESHOLD = 80;

    if (!mediaWrapper) return;

    // Target the actual media element, not the badge overlay
    function getMediaElement() {
        return mediaWrapper.querySelector('img, video');
    }

    mediaWrapper.addEventListener('touchstart', (e) => {
        touchStartX = e.changedTouches[0].screenX;
        touchStartY = e.changedTouches[0].screenY;
        isSwiping = true;
        currentDeltaX = 0;

        const activeMedia = getMediaElement();
        if (activeMedia) {
            activeMedia.style.transition = 'none';
        }
    }, { passive: false });

    mediaWrapper.addEventListener('touchmove', (e) => {
        if (!isSwiping) return;

        const currentX = e.changedTouches[0].screenX;
        const currentY = e.changedTouches[0].screenY;

        const diffX = currentX - touchStartX;
        const diffY = currentY - touchStartY;

        if (Math.abs(diffY) > Math.abs(diffX) && Math.abs(diffX) < 20) {
            isSwiping = false;
            return;
        }

        if (e.cancelable) e.preventDefault();
        currentDeltaX = diffX;

        const activeMedia = getMediaElement();
        if (activeMedia) {
            activeMedia.style.transform = `translateX(${currentDeltaX}px) rotate(${currentDeltaX * 0.03}deg)`;
        }
    }, { passive: false });

    mediaWrapper.addEventListener('touchend', (e) => {
        if (!isSwiping) return;
        isSwiping = false;

        const activeMedia = getMediaElement();
        if (activeMedia) {
            if (Math.abs(currentDeltaX) > SWIPE_THRESHOLD) {
                activeMedia.style.transition = 'transform 0.3s cubic-bezier(0.2, 0.8, 0.2, 1), opacity 0.3s ease';
                const sign = currentDeltaX > 0 ? 1 : -1;
                activeMedia.style.transform = `translateX(${sign * 150}%) rotate(${sign * 15}deg)`;
                activeMedia.style.opacity = '0';

                setTimeout(() => {
                    if (currentDeltaX > 0) onPrev();
                    else onNext();
                }, 250);
            } else {
                activeMedia.style.transition = 'transform 0.3s cubic-bezier(0.2, 0.8, 0.2, 1)';
                activeMedia.style.transform = 'translateX(0) rotate(0deg)';
            }
        }
        currentDeltaX = 0;
    });
}
