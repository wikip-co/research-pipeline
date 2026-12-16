const tour = document.querySelector('.tour');
const steps = [...tour.querySelectorAll('.steps a')];
const slides = [...tour.querySelectorAll('figure')];
const next = document.querySelector('#next');
let current = 0;

function showStep(index, updateUrl = true) {
  current = (index + slides.length) % slides.length;
  slides.forEach((slide, i) => {
    slide.hidden = i !== current;
    if (i === current) steps[i].setAttribute('aria-current', 'step');
    else steps[i].removeAttribute('aria-current');
  });
  document.querySelector('#count').textContent = (current + 1) + ' / ' + slides.length;
  document.querySelector('#full').href = slides[current].querySelector('a').href;
  next.textContent = current === slides.length - 1 ? 'Restart ↺' : 'Next →';
  const tab = steps[current];
  const nav = tab.parentElement;
  if (nav.scrollWidth > nav.clientWidth) {
    nav.scrollLeft = tab.offsetLeft - nav.offsetLeft - (nav.clientWidth - tab.offsetWidth) / 2;
  }
  if (updateUrl) history.replaceState(null, '', tab.hash);
}

steps.forEach((step, i) => step.addEventListener('click', event => {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  showStep(i);
}));
document.querySelector('#prev').addEventListener('click', () => showStep(current - 1));
next.addEventListener('click', () => showStep(current + 1));
tour.addEventListener('keydown', event => {
  if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return;
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
  event.preventDefault();
  showStep(current + (event.key === 'ArrowRight' ? 1 : -1));
  if (steps.includes(event.target)) steps[current].focus({preventScroll:true});
});
function fromHash() {
  const index = steps.findIndex(step => step.hash === location.hash);
  if (index >= 0) showStep(index, false);
}
window.addEventListener('hashchange', fromHash);
showStep(0, false);
fromHash();
tour.querySelector('.controls').hidden = false;
