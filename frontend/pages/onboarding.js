const STORAGE_KEY = 'onboardingPreferences';

const form = document.getElementById('onboarding-form');
const steps = Array.from(document.querySelectorAll('.step'));
const backBtn = document.getElementById('back-btn');
const nextBtn = document.getElementById('next-btn');
const restartBtn = document.getElementById('restart-btn');
const progressBar = document.getElementById('progress-bar');
const progress = document.querySelector('.progress');
const stepLabel = document.getElementById('step-label');
const done = document.getElementById('done');
const summary = document.getElementById('summary');

const distance = document.getElementById('distance');
const distanceOutput = document.getElementById('distance-output');
const priceVsLocation = document.getElementById('price-vs-location');
const priceVsLocationText = document.getElementById('price-vs-location-text');
const budgetError = document.getElementById('budget-error');

let current = 0;

function showStep(index) {
  current = index;
  steps.forEach((step, i) => {
    step.hidden = i !== index;
  });

  const percent = (index / steps.length) * 100;
  progressBar.style.width = percent + '%';
  progress.setAttribute('aria-valuenow', Math.round(percent));
  stepLabel.textContent = 'Step ' + (index + 1) + ' of ' + steps.length;

  backBtn.hidden = index === 0;
  nextBtn.textContent = index === steps.length - 1 ? 'Finish' : 'Next';
}

function describePriceVsLocation(value) {
  if (value <= 25) return 'Price matters most. I\'ll travel for a good deal.';
  if (value >= 75) return 'Location matters most. Closer is better.';
  return 'A balance of both';
}

function validateStep() {
  budgetError.hidden = true;

  // Native checks (min, step) for the inputs on the visible step
  const inputs = steps[current].querySelectorAll('input, textarea');
  for (const input of inputs) {
    if (!input.checkValidity()) {
      input.reportValidity();
      return false;
    }
  }

  if (current === 3) {
    const min = form.budgetMin.value;
    const max = form.budgetMax.value;
    if (min !== '' && max !== '' && Number(min) > Number(max)) {
      budgetError.hidden = false;
      return false;
    }
  }

  return true;
}

function collectPreferences() {
  const data = new FormData(form);
  return {
    stores: data.getAll('stores'),
    otherStores: data.get('otherStores').split(',').map((s) => s.trim()).filter(Boolean),
    groceryTypes: data.getAll('groceryTypes'),
    maxDistanceMiles: Number(data.get('distance')),
    transport: data.get('transport'),
    priceTier: data.get('priceTier'),
    weeklyBudgetMin: data.get('budgetMin') === '' ? null : Number(data.get('budgetMin')),
    weeklyBudgetMax: data.get('budgetMax') === '' ? null : Number(data.get('budgetMax')),
    priceVsLocation: Number(data.get('priceVsLocation')), // 0 = lowest price, 100 = closest
    extras: data.getAll('extras'),
    notes: data.get('notes').trim(),
  };
}

function addSummaryRow(label, value) {
  const dt = document.createElement('dt');
  dt.textContent = label;
  const dd = document.createElement('dd');
  dd.textContent = value;
  summary.append(dt, dd);
}

function list(items) {
  return items.length ? items.join(', ') : 'None selected';
}

function renderSummary(prefs) {
  summary.replaceChildren();

  addSummaryRow('Favorite stores', list([...prefs.stores, ...prefs.otherStores]));
  addSummaryRow('Groceries', list(prefs.groceryTypes));
  addSummaryRow('Max distance', prefs.maxDistanceMiles + ' miles by ' + prefs.transport.toLowerCase());

  const min = prefs.weeklyBudgetMin;
  const max = prefs.weeklyBudgetMax;
  let budget = 'Not set';
  if (min !== null && max !== null) budget = '$' + min + ' to $' + max;
  else if (min !== null) budget = 'At least $' + min;
  else if (max !== null) budget = 'Up to $' + max;
  addSummaryRow('Price tier', prefs.priceTier);
  addSummaryRow('Weekly budget', budget);

  addSummaryRow('Price vs. location', describePriceVsLocation(prefs.priceVsLocation));
  addSummaryRow('Extras', list(prefs.extras));
  addSummaryRow('Notes', prefs.notes || 'None');
}

function finish() {
  const prefs = collectPreferences();

  // Swap this for a fetch() POST once the backend exists
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
  } catch (err) {
    console.warn('Could not save preferences locally', err);
  }

  renderSummary(prefs);
  form.hidden = true;
  done.hidden = false;
  progressBar.style.width = '100%';
  progress.setAttribute('aria-valuenow', 100);
  stepLabel.textContent = 'Complete';
}

nextBtn.addEventListener('click', () => {
  if (!validateStep()) return;
  if (current === steps.length - 1) {
    finish();
  } else {
    showStep(current + 1);
  }
});

backBtn.addEventListener('click', () => {
  if (current > 0) showStep(current - 1);
});

restartBtn.addEventListener('click', () => {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch (err) {
    // storage unavailable, nothing to clear
  }
  form.reset();
  distanceOutput.textContent = distance.value + ' miles';
  priceVsLocationText.textContent = describePriceVsLocation(Number(priceVsLocation.value));
  done.hidden = true;
  form.hidden = false;
  showStep(0);
});

distance.addEventListener('input', () => {
  distanceOutput.textContent = distance.value + (distance.value === '1' ? ' mile' : ' miles');
});

priceVsLocation.addEventListener('input', () => {
  priceVsLocationText.textContent = describePriceVsLocation(Number(priceVsLocation.value));
});

// Don't let Enter submit/reload the page
form.addEventListener('submit', (event) => event.preventDefault());

showStep(0);
