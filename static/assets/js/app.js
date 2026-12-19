(() => {
  const form = document.querySelector('[data-weather-form]');
  if (!form) {
    return;
  }

  const button = form.querySelector('[data-submit-btn]');
  const label = button ? button.querySelector('.btn-label') : null;
  const input = form.querySelector('input[name="city"]');
  const defaultLabel = label ? label.textContent : 'Search';

  form.addEventListener('submit', () => {
    if (input) {
      input.value = input.value.trim();
    }
    if (!form.checkValidity() || !button) {
      return;
    }
    button.disabled = true;
    if (label) {
      label.textContent = 'Searching...';
    }
  });

  // Restore button state if the page is restored from bfcache.
  window.addEventListener('pageshow', () => {
    if (button) {
      button.disabled = false;
    }
    if (label) {
      label.textContent = defaultLabel;
    }
  });
})();
