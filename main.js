document.documentElement.classList.add('has-js');

const stage = document.querySelector('.tour-stage');
const screen = stage.querySelector('.terminal-screen');
const steps = [...document.querySelectorAll('.tour-step')];
const scenes = [...screen.querySelectorAll('.scene')];
const chapterLinks = [...stage.querySelectorAll('.scene-nav a')];
const stageTitle = document.querySelector('#stage-title');
const stageTag = document.querySelector('#stage-tag');
const desktop = window.matchMedia('(min-width: 52.01rem)');
const themeShot = document.querySelector('#theme-shot');
const themeStatus = document.querySelector('#theme-status');
const themeButtons = [...document.querySelectorAll('[data-theme]')];
let currentChapter = '';
let currentTheme = 'catppuccin-mocha';
let framePending = false;

function showChapter(chapter) {
  if (currentChapter === chapter.id) return;
  currentChapter = chapter.id;

  for (const scene of scenes) {
    const active = scene.dataset.scene === currentChapter;
    scene.classList.toggle('active', active);
    scene.setAttribute('aria-hidden', String(!active));
  }
  for (const link of chapterLinks) {
    if (link.hash === `#${currentChapter}`) link.setAttribute('aria-current', 'step');
    else link.removeAttribute('aria-current');
  }
  stageTitle.textContent = chapter.dataset.title;
  stageTag.textContent = chapter.dataset.tag ?? (currentChapter === 'themes' ? currentTheme : 'github-dark');
  stageTag.classList.toggle('is-ghost', currentChapter === 'ghost-mode');
}

function updateScroll() {
  framePending = false;
  const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
  document.documentElement.style.setProperty('--scroll', maxScroll > 0 ? Math.min(1, Math.max(0, window.scrollY / maxScroll)) : 0);

  const screenBounds = screen.getBoundingClientRect();
  const chapterFocus = desktop.matches
    ? screenBounds.top + screenBounds.height * 0.53
    : screenBounds.bottom + (window.innerHeight - screenBounds.bottom) * 0.36;
  let closestStep = steps[0];
  let closestDistance = Infinity;
  for (const step of steps) {
    const bounds = step.getBoundingClientRect();
    const distance = Math.abs(bounds.top + bounds.height / 2 - chapterFocus);
    if (distance < closestDistance) {
      closestDistance = distance;
      closestStep = step;
    }
  }
  showChapter(closestStep);
}

function requestScrollUpdate() {
  if (framePending) return;
  framePending = true;
  window.requestAnimationFrame(updateScroll);
}

window.addEventListener('scroll', requestScrollUpdate, { passive: true });
window.addEventListener('resize', requestScrollUpdate);
window.addEventListener('load', requestScrollUpdate);
window.addEventListener('pageshow', requestScrollUpdate);
requestScrollUpdate();

for (const button of themeButtons) {
  button.addEventListener('click', () => {
    currentTheme = button.dataset.theme;
    themeShot.src = `assets/theme-${currentTheme}.png`;
    themeShot.alt = `A Peyk group chat in ${button.dataset.name}`;
    for (const choice of themeButtons) choice.setAttribute('aria-pressed', String(choice === button));
    if (currentChapter === 'themes') stageTag.textContent = currentTheme;
    themeStatus.textContent = `Previewing ${button.dataset.name}.`;
  });
}

const receiptRead = document.querySelector('#receipt-read');
const receiptReply = document.querySelector('#receipt-reply');
const receiptReset = document.querySelector('#receipt-reset');
const receiptTicks = document.querySelector('#receipt-ticks');
const receiptStatus = document.querySelector('#receipt-status');
const receiptIntro = receiptStatus.textContent;
const ghostScene = screen.querySelector('.ghost-scene');
const ghostReceiptLabel = ghostScene.querySelector('#ghost-receipt-label');

function showGhostReceipt(state, label) {
  ghostScene.dataset.receipt = state;
  ghostReceiptLabel.textContent = label;
}

receiptRead.addEventListener('click', () => {
  showGhostReceipt('held', 'Receipt held');
  receiptStatus.textContent = 'You’ve read it. The sender still sees one tick.';
  receiptRead.disabled = true;
  receiptReply.disabled = false;
  receiptReply.focus({ preventScroll: true });
});

receiptReply.addEventListener('click', () => {
  showGhostReceipt('sent', 'Receipt sent');
  receiptTicks.textContent = '✓✓';
  receiptTicks.setAttribute('aria-label', 'Two ticks');
  receiptStatus.textContent = 'You’ve replied. The sender now sees two ticks.';
  receiptRead.hidden = true;
  receiptReply.hidden = true;
  receiptReset.hidden = false;
  receiptReset.focus({ preventScroll: true });
});

receiptReset.addEventListener('click', () => {
  showGhostReceipt('paused', 'Read receipts paused');
  receiptTicks.textContent = '✓';
  receiptTicks.setAttribute('aria-label', 'One tick');
  receiptStatus.textContent = receiptIntro;
  receiptRead.hidden = false;
  receiptRead.disabled = false;
  receiptReply.hidden = false;
  receiptReply.disabled = true;
  receiptReset.hidden = true;
  receiptRead.focus({ preventScroll: true });
});

const demo = document.querySelector('#key-demo');
const rows = [...demo.querySelectorAll('.demo-row')];
const demoStatus = demo.querySelector('#demo-status');
let selectedChat = 0;
let chatOpen = false;

function useDemoKey(key) {
  if (key === 'j' || key === 'ArrowDown') selectedChat = (selectedChat + 1) % rows.length;
  if (key === 'k' || key === 'ArrowUp') selectedChat = (selectedChat - 1 + rows.length) % rows.length;
  chatOpen = key === 'Enter' ? !chatOpen : false;

  for (const [index, row] of rows.entries()) {
    row.classList.toggle('selected', index === selectedChat);
    if (index === selectedChat) row.setAttribute('aria-current', 'true');
    else row.removeAttribute('aria-current');
  }
  const [name, message] = rows[selectedChat].children;
  demoStatus.textContent = chatOpen ? `${name.textContent}: ${message.textContent}` : `Selected: ${name.textContent}`;
  const openButton = demo.querySelector('[data-key="Enter"]');
  openButton.lastChild.textContent = chatOpen ? ' Close' : ' Open';
}

demo.addEventListener('keydown', (event) => {
  const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
  if (event.altKey || event.ctrlKey || event.metaKey || event.target !== demo) return;
  if (!['j', 'k', 'ArrowDown', 'ArrowUp', 'Enter', 'Escape'].includes(key)) return;
  event.preventDefault();
  useDemoKey(key);
});

for (const button of demo.querySelectorAll('[data-key]')) {
  button.addEventListener('click', () => useDemoKey(button.dataset.key));
}

const copyStatus = document.querySelector('#copy-status');
const copyTimers = new WeakMap();
for (const button of document.querySelectorAll('[data-copy]')) {
  button.addEventListener('click', async () => {
    const command = document.getElementById(button.dataset.copy);
    window.clearTimeout(copyTimers.get(button));
    try {
      await navigator.clipboard.writeText(command.textContent);
      button.textContent = 'Copied';
      copyStatus.textContent = 'Command copied.';
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(command);
      selection.removeAllRanges();
      selection.addRange(range);
      copyStatus.textContent = 'Command selected. Press Control+C to copy.';
    }
    copyTimers.set(button, window.setTimeout(() => { button.textContent = 'Copy'; }, 2200));
  });
}
