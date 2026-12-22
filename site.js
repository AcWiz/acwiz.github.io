const navigation = [...document.querySelectorAll('.section-nav a')];
const sections = navigation.map(link => document.querySelector(link.hash));
const bar = document.querySelector('.masthead');
const languageLink = document.querySelector('.language-nav a');

// Near the footer, several anchors can share the same scroll position.
function updateNavigation() {
  const atBottom = window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2;
  const target = document.getElementById(location.hash.slice(1));
  const targetSection = target?.closest('section');
  const targetTop = target?.getBoundingClientRect().top;
  const headingLimit = bar.offsetHeight + 55;
  const atTarget = targetSection && targetTop >= bar.offsetHeight - 1 &&
    targetTop < window.innerHeight && (atBottom || targetTop <= headingLimit);

  let active = sections.findLastIndex(section => section.getBoundingClientRect().top <= headingLimit);
  if (atTarget) active = sections.indexOf(targetSection);
  else if (atBottom && window.scrollY > 0) active = sections.length - 1;
  const current = navigation[Math.max(0, active)];
  for (const link of navigation) {
    if (link === current) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }

  const fragment = atTarget ? location.hash : current.hash;
  languageLink.hash = window.scrollY > 0 || atTarget ? fragment : '';
}

updateNavigation();
window.addEventListener('scroll', updateNavigation, { passive: true });
window.addEventListener('hashchange', updateNavigation);
window.addEventListener('pageshow', updateNavigation);
window.addEventListener('resize', updateNavigation);

const isChinese = document.documentElement.lang === 'zh-CN';
const copy = document.querySelector('.copy');
if (navigator.clipboard?.writeText) {
  const initialLabel = copy.textContent;
  let reset;
  copy.hidden = false;
  copy.setAttribute('aria-live', 'polite');
  copy.addEventListener('click', async () => {
    const address = document.querySelector('.email-link').textContent.trim();
    try {
      await navigator.clipboard.writeText(address);
      copy.textContent = isChinese ? '已复制' : 'Copied';
    } catch {
      copy.textContent = isChinese ? '请选中邮箱手动复制' : 'Select the address to copy';
    }
    clearTimeout(reset);
    reset = setTimeout(() => { copy.textContent = initialLabel; }, 2400);
  });
}

// The thumbnail links still open the original files without dialog support.
const viewer = document.querySelector('.figure-viewer');
if (viewer?.showModal) {
  const heading = viewer.querySelector('#figure-heading');
  const original = viewer.querySelector('a');
  const image = new Image();
  for (const link of document.querySelectorAll('.figure-link')) {
    link.setAttribute('aria-haspopup', 'dialog');
    link.addEventListener('click', event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const venue = link.closest('.publication').querySelector('.venue strong').textContent;
      heading.textContent = `${venue} · ${isChinese ? '图 1' : 'Figure 1'}`;
      original.href = link.href;
      image.alt = link.querySelector('img').alt;
      image.src = link.href;
      viewer.append(image);
      viewer.showModal();
    });
  }
  viewer.addEventListener('click', event => {
    if (event.target === viewer) viewer.close();
  });
}
