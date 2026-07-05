// ── Utilities ────────────────────────────────────────────────────────────────
const fmt = n => '₦' + Number(n).toLocaleString('en-NG', {minimumFractionDigits:0, maximumFractionDigits:0});
const $ = id => document.getElementById(id);
const show = id => { const el=$(id); if(el) el.style.display=''; };
const hide = id => { const el=$(id); if(el) el.style.display='none'; };

function flash(msg, type='success') {
  const d = document.createElement('div');
  d.className = `flash flash-${type}`;
  d.textContent = msg;
  const c = document.querySelector('.container') || document.body;
  c.prepend(d);
  setTimeout(() => d.remove(), 5000);
}

function copyText(text) {
  navigator.clipboard.writeText(text).then(() => flash('Copied to clipboard!'));
}

// ── Live Feed ────────────────────────────────────────────────────────────────
async function loadFeed() {
  const el = $('live-feed');
  if (!el) return;
  try {
    const r = await fetch('/api/feed');
    const items = await r.json();
    if (!items.length) { el.innerHTML = '<div class="feed-item"><span class="feed-dot"></span>Be the first to withdraw today!</div>'; return; }
    el.innerHTML = items.map(i => `
      <div class="feed-item">
        <span class="feed-dot"></span>
        <span><strong>${i.name}</strong> just withdrew <span class="text-gold fw-bold">${fmt(i.amount)}</span></span>
      </div>`).join('');
  } catch(e) {}
}

// ── Spin Wheel ───────────────────────────────────────────────────────────────
function drawWheel(canvas, prizes, rotation=0) {
  const ctx = canvas.getContext('2d');
  const cx = canvas.width/2, cy = canvas.height/2, r = cx - 4;
  const seg = (2 * Math.PI) / prizes.length;
  const colors = ['#00C853','#F59E0B','#3B82F6','#EF4444','#8B5CF6','#EC4899'];

  ctx.clearRect(0, 0, canvas.width, canvas.height);
  prizes.forEach((p, i) => {
    const start = rotation + i * seg;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, r, start, start + seg);
    ctx.closePath();
    ctx.fillStyle = colors[i % colors.length];
    ctx.fill();
    ctx.strokeStyle = '#0a0e1a';
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(start + seg/2);
    ctx.textAlign = 'right';
    ctx.fillStyle = '#fff';
    ctx.font = 'bold 13px Segoe UI';
    ctx.fillText(p.label, r - 10, 5);
    ctx.restore();
  });

  // Center circle
  ctx.beginPath();
  ctx.arc(cx, cy, 22, 0, 2*Math.PI);
  ctx.fillStyle = '#0a0e1a';
  ctx.fill();
  ctx.strokeStyle = '#F59E0B';
  ctx.lineWidth = 3;
  ctx.stroke();
}

function initSpinWheel() {
  const canvas = $('wheel');
  if (!canvas || !SPIN_PRIZES || !SPIN_PRIZES.length) return;
  canvas.width = 280; canvas.height = 280;
  let rotation = -Math.PI / 2; // start with first segment at top
  drawWheel(canvas, SPIN_PRIZES, rotation);

  const btn = $('spin-btn');
  if (!btn) return;

  btn.addEventListener('click', async () => {
    btn.disabled = true;
    $('spin-result').textContent = 'Spinning...';

    try {
      const r = await fetch('/api/spin', {method:'POST', headers:{'Content-Type':'application/json'}});
      const d = await r.json();
      if (d.error) { flash(d.error, 'error'); btn.disabled=false; $('spin-result').textContent=''; return; }

      // Animate to winning segment
      const seg = (2 * Math.PI) / SPIN_PRIZES.length;
      const targetAngle = -(d.index * seg + seg/2); // pointer at top = -π/2
      const spins = 5 * 2 * Math.PI;
      const finalAngle = spins + targetAngle - (rotation % (2*Math.PI));
      const duration = 4000;
      const start = performance.now();
      const startRot = rotation;

      function animate(now) {
        const elapsed = now - start;
        const progress = Math.min(elapsed / duration, 1);
        const ease = 1 - Math.pow(1 - progress, 3);
        rotation = startRot + finalAngle * ease;
        drawWheel(canvas, SPIN_PRIZES, rotation);
        if (progress < 1) { requestAnimationFrame(animate); }
        else {
          $('spin-result').innerHTML = `You won <span class="text-gold">${d.label}</span>! 🎉`;
          flash(`You won ${d.label} from the spin wheel!`);
          // Update nav balance
          const nb = document.querySelector('.nav-balance');
          if (nb) {
            const cur = parseFloat(nb.dataset.balance||0);
            const newBal = cur + d.amount;
            nb.textContent = fmt(newBal);
            nb.dataset.balance = newBal;
          }
        }
      }
      requestAnimationFrame(animate);
    } catch(e) { flash('Spin failed, try again', 'error'); btn.disabled=false; }
  });
}

// ── Quiz ─────────────────────────────────────────────────────────────────────
let quizQuestions = [], quizIndex = 0, quizScore = 0, quizAnswered = false;

function initQuiz() {
  const startBtn = $('quiz-start-btn');
  if (!startBtn) return;

  startBtn.addEventListener('click', async () => {
    startBtn.disabled = true;
    try {
      const r = await fetch('/api/quiz/start', {method:'POST'});
      const d = await r.json();
      if (d.error) { flash(d.error, 'error'); startBtn.disabled=false; return; }
      quizQuestions = d.questions;
      quizIndex = 0; quizScore = 0;
      hide('quiz-start'); show('quiz-game');
      renderQuestion();
    } catch(e) { flash('Failed to start quiz', 'error'); startBtn.disabled=false; }
  });
}

function renderQuestion() {
  if (quizIndex >= quizQuestions.length) { showQuizResult(); return; }
  const q = quizQuestions[quizIndex];
  quizAnswered = false;

  const pct = (quizIndex / quizQuestions.length) * 100;
  document.querySelector('.quiz-progress-bar').style.width = pct + '%';
  $('quiz-counter').textContent = `Question ${quizIndex+1} of ${quizQuestions.length}`;
  $('quiz-category').textContent = q.category;
  $('quiz-question-text').textContent = q.question;

  const opts = $('quiz-options');
  opts.innerHTML = ['A','B','C','D'].map(k => `
    <div class="quiz-option" data-key="${k}" data-qid="${q.id}">
      <span class="opt-key">${k}</span>
      <span>${q.options[k]}</span>
    </div>`).join('');

  opts.querySelectorAll('.quiz-option').forEach(el => {
    el.addEventListener('click', () => submitAnswer(el));
  });
}

async function submitAnswer(el) {
  if (quizAnswered) return;
  quizAnswered = true;
  const key = el.dataset.key;
  const qid = parseInt(el.dataset.qid);

  try {
    const r = await fetch('/api/quiz/answer', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({question_id: qid, answer: key})
    });
    const d = await r.json();
    el.classList.add(d.correct ? 'correct' : 'wrong');
    if (!d.correct) {
      document.querySelector(`[data-key="${d.correct_answer}"]`)?.classList.add('correct');
    } else {
      quizScore += d.earned;
    }
    setTimeout(() => { quizIndex++; renderQuestion(); }, 1200);
  } catch(e) {}
}

function showQuizResult() {
  hide('quiz-game'); show('quiz-result');
  $('quiz-final-score').textContent = fmt(quizScore);
  $('quiz-correct-count').textContent = `${quizQuestions.length} questions answered`;
  if (quizScore > 0) flash(`Quiz done! You earned ${fmt(quizScore)}`);
}

// ── Withdrawal ───────────────────────────────────────────────────────────────
function initWithdrawal() {
  const bankSel  = $('bank-select');
  const accInput = $('account-number');
  const accName  = $('account-name');
  const verifyBtn= $('verify-btn');
  const form     = $('withdrawal-form');

  if (!form) return;

  if (verifyBtn) {
    verifyBtn.addEventListener('click', async () => {
      const bank_code = bankSel?.value;
      const account_number = accInput?.value?.trim();
      if (!bank_code || account_number?.length !== 10) { flash('Enter a valid 10-digit account number', 'error'); return; }
      verifyBtn.textContent = 'Verifying...'; verifyBtn.disabled = true;
      try {
        const r = await fetch('/api/verify-account', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({account_number, bank_code})
        });
        const d = await r.json();
        if (d.account_name) { accName.value = d.account_name; flash('Account verified: ' + d.account_name); }
        else { flash(d.error || 'Could not verify', 'error'); }
      } catch(e) { flash('Verification error', 'error'); }
      verifyBtn.textContent = 'Verify'; verifyBtn.disabled = false;
    });
  }

  form.addEventListener('submit', async e => {
    e.preventDefault();
    const amount = parseFloat($('withdraw-amount')?.value||0);
    const bank_code = bankSel?.value;
    const bank_name = bankSel?.options[bankSel.selectedIndex]?.text;
    const account_number = accInput?.value?.trim();
    const account_name = accName?.value?.trim();
    const btn = form.querySelector('button[type=submit]');

    if (!amount || !bank_code || !account_number || !account_name) { flash('Fill all fields', 'error'); return; }
    btn.disabled = true; btn.textContent = 'Submitting...';

    try {
      const r = await fetch('/api/withdrawal/request', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({amount, bank_code, bank_name, account_number, account_name})
      });
      const d = await r.json();
      if (d.ok) { flash(d.message); form.reset(); }
      else { flash(d.error || 'Failed', 'error'); }
    } catch(e) { flash('Network error', 'error'); }
    btn.disabled = false; btn.textContent = 'Request Withdrawal';
  });
}

// ── Init ─────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  loadFeed();
  setInterval(loadFeed, 15000);
  initSpinWheel();
  initQuiz();
  initWithdrawal();

  // Active nav highlight
  const path = location.pathname;
  document.querySelectorAll('.nav-item').forEach(el => {
    if (el.dataset.path && path.startsWith(el.dataset.path)) el.classList.add('active');
  });
});
