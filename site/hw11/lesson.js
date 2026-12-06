/* Lesson content: Homework 11, scope, modules, functions and recursion.
   Built from the teacher's Classroom posting (Q1 scope and modules, Q2 converting code to a function
   and recursion, bonus on a recursive countdown). The function machines show look-alike functions,
   so they don't give the answers away. Picture: fn – {functions: [{code, args}]} (app.js buildFn).
   sys.stdin.readline() reads from the input() answer box next to Run (labkit._Stdin). */
(function () {
  const has = (c, re) => re.test(c.code);
  const DEF = (name, params) => new RegExp(`^\\s*def\\s+${name}\\s*\\(\\s*${params}\\s*\\)\\s*:`, 'm');
  const CALL = (name, args) => new RegExp(`(^|[^\\w.])${name}\\s*\\(\\s*${args}\\s*\\)`, 'm');
  // a call outside the def line itself
  const calls = (c, re) => re.test(c.code.split('\n').filter(l => !/^\s*def\s/.test(l)).join('\n'));
  // the def block of one function (its def line and the indented lines under it)
  const body = (c, name) => {
    const lines = c.code.split('\n'), i = lines.findIndex(l => new RegExp(`^def\\s+${name}\\s*\\(`).test(l));
    if (i < 0) return '';
    const out = [lines[i]];
    for (const l of lines.slice(i + 1)) { if (l.trim() && !/^\s/.test(l)) break; out.push(l); }
    return out.join('\n');
  };
  const inDef = (c, name, re) => re.test(body(c, name));
  // lines in this order somewhere in the output (other lines may sit between them)
  const inOrder = (outs, want) => { let k = 0; for (const l of outs) if (k < want.length && l === want[k]) k++; return k === want.length; };

  const SCOPE = 'i = 5\na = 9\ndef f(arg=i):\n    a = 12\n    print("a = ", a)\n    print(arg)\ni = 6\nf()\nprint(a)';
  const FACT = 'def factorial(n):\n    if n <= 1:\n        return 1\n    return n * factorial(n - 1)\n\nprint("2! =", factorial(2))\nprint("3! =", factorial(3))\nprint("4! =", factorial(4))\nprint("5! =", factorial(5))';
  // the posting shows countdown(n - 1) level with else:, which would never stop; the page uses the
  // version the questions describe (the call inside else). See "For the teacher".
  const COUNTDOWN = 'def countdown(n):\n    if n <= 0:\n        print("Blastoff!")\n    else:\n        print(n)\n        countdown(n - 1)\n\ncountdown(3)';
  const NO_BASE = 'def no_base(n):\n    return n * no_base(n - 1)\n\nprint(no_base(4))';
  const HEADACHE = 'What is 13 + 49 + 84 + 155 + 97? A headache!';

  // look-alikes for the pictures
  const SHELF = "def shelf(books=size):\n    b = 100\n    print('b inside =', b)\n    print('books =', books)";
  const STAMP = "def stamp():\n    return time.strftime('%A')";
  const TICKET = "def ticket(height):\n    if height >= 120 and height <= 200:\n        print('Welcome aboard!')\n    else:\n        print('Sorry, not this ride.')";
  const TOTAL = 'def total(n):\n    if n <= 0:\n        return 0\n    return n + total(n - 1)';
  const FOREVER = 'def forever(n):\n    return n + forever(n - 1)';
  const STAIRS = "def stairs(n):\n    if n <= 0:\n        print('Ground floor!')\n    else:\n        print('Floor', n)\n        stairs(n - 1)";

  const WHY = 'answered (teacher grades this one)';
  const ASCTIME_RE = /\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) [ \d]\d \d\d:\d\d:\d\d \d{4}\b/;
  const READLINE = /sys\s*\.\s*stdin\s*\.\s*readline\s*\(\s*\)/;
  // the line read is printed: print(sys.stdin.readline()) or line = sys.stdin.readline() … print(…line…)
  const printsRead = code => /print\s*\(\s*sys\s*\.\s*stdin\s*\.\s*readline\s*\(\s*\)/.test(code)
    || (m => !!m && new RegExp(`print\\s*\\([^\\n]*\\b${m[1]}\\b`).test(code.slice(m.index + m[0].length)))(/\b(\w+)\s*=\s*sys\s*\.\s*stdin\s*\.\s*readline\s*\(\s*\)/.exec(code));
  const SCOPE_OUT = s => /\b12\b\D+\b5\b\D+\b9\b/.test(s);
  const FACT_OUT = s => /=\s*2\b[\s\S]*=\s*6\b[\s\S]*=\s*24\b[\s\S]*=\s*120\b/.test(s) || /\b2\b\D+\b6\b\D+\b24\b\D+\b120\b/.test(s);
  const COUNT_OUT = s => /\b3\b\D+\b2\b\D+\b1\b\D*blast\s*off/i.test(s);
  const DEFAULT_RE = /default|def\b|defined|made|created|written|first|already|before|saved|remember|stored|start/i;
  const LOCAL_RE = /local|inside|within|in (a|the) function|only|own|different|separate|global|outside/i;
  const MODULE_RE = /file|code|function|tool|librar|collection|package|bundle|group|set of|someone|borrow|import/i;
  const REUSE_RE = /reuse|re-use|again|repeat|many|more than once|times|call|any age|different|name|organi|short|copy|clean|easier|easy/i;
  const ITSELF_RE = /itself|its own|same function|calls (it|the function)|call (it|the function)/i;
  const STOP_RE = /stop|end|forever|infinite|never|keep|crash|error|finish|loop/i;

  window.LESSON = {
    id: 'hw11',
    title: 'Homework 11: Scope, Modules and Recursion',
    questions: [
      {
        id: 'q1', title: 'Scope & Modules', var: 'b', vars: ['b'],
        setup: `import time\nimport sys\nsize = 3\nb = 7\n\n${SHELF}\n\n${STAMP}\n\nsize = 4`,
        init: () => 7,
        cellSetup: 'b = 7',  // no imports here: the practice boxes copy this namespace, and a module can't be copied
        ask: 'Hello Python',
        fn: {
          functions: [
            { code: SHELF, args: [] },
            { code: STAMP, args: [] },
          ],
        },
        starter: `# Part A: Scope Discussion Example
#
# Look at this code:
#     i = 5
#     a = 9
#     def f(arg=i):
#         a = 12
#         print("a = ", a)
#         print(arg)
#     i = 6
#     f()
#     print(a)

# 1. What does this program print? List every line of output in order.
#    Write your answer as comments below.


# 2. Explain why arg prints the value it does, even though i was changed to 6
#    before f() was called. Write your answer as comments below.


# 3. Explain why the final print(a) does not print 12. Write your answer as
#    comments below.


# Part B: Modules

# 4. Write code using import time that prints the current date and time using
#    time.asctime().


# 5. Write code using import sys that reads one line from the user (standard
#    input) and prints it back using sys.stdin.readline(). Type the line in the
#    input() answer box next to Run.


# 6. In your own words, what is a Module in Python? Give one example of a
#    module used in this homework. Write your answer as comments below.
`,
        tasks: [
          {
            pts: 10, text: `Look at this code:<pre>${SCOPE}</pre>What does this program print? List every line of output in order.`,
            hint: 'Work it out line by line before you run it. Which <code>a</code> does each <code>print</code> see? Then run it in the box to check, and write the lines as comments.',
            cell: { why: true, rows: 3, tryCode: SCOPE, ok: SCOPE_OUT, label: '# Your guess first: every line it prints, in order', ph: 'a = …\n…\n…', okMsg: '✓ that\'s it. Run it below to see.', whyHint: 'Not quite. There are three lines. Which a does the print inside f() see, which value did arg get, and which a does the last print see? Run it below to check.', anchor: '#    Write your answer as comments below.' },
            check: c => SCOPE_OUT(c.notes(1)), doneLabel: 'listed',
          },
          {
            pts: 5, text: 'Explain why <code>arg</code> prints the value it does, even though <code>i</code> was changed to 6 before <code>f()</code> was called.',
            hint: 'Press <code>shelf()</code> in the picture. <code>size</code> was 3 when <code>def shelf</code> ran, and 4 by the time you call it. Which one does <code>books</code> get? When does Python work out a default?',
            cell: { why: true, ok: s => s.length >= 15 && /\b5\b|five/i.test(s) && DEFAULT_RE.test(s), label: '# Why does arg print what it does?', ph: 'arg prints 5 because …', whyHint: 'Say what arg prints, and when Python worked out the default value arg=i.', anchor: '#    before f() was called. Write your answer as comments below.' },
            check: c => { const n = c.notes(2); return n.length >= 15 && /\b5\b|five/i.test(n) && DEFAULT_RE.test(n); }, doneLabel: WHY,
          },
          {
            pts: 5, text: 'Explain why the final <code>print(a)</code> does not print 12.',
            hint: 'Press <code>shelf()</code>, then <code>print(b)</code>. The function set its own <code>b = 100</code>. Did the <code>b</code> outside change?',
            cell: { why: true, ok: s => s.length >= 15 && LOCAL_RE.test(s), label: '# Why doesn\'t the last print(a) show 12?', ph: 'The a = 12 inside f() is … so the last print(a) …', whyHint: 'Say where a = 12 lives, and which a the last line prints.', anchor: '#    comments below.' },
            check: c => { const n = c.notes(3); return n.length >= 15 && LOCAL_RE.test(n); }, doneLabel: WHY,
          },
          {
            pts: 5, text: 'Write code using <code>import time</code> that prints the current date and time using <code>time.asctime()</code>.',
            hint: '<code>import time</code> opens the toolbox; <code>time.asctime()</code> is one tool in it, and it <em>returns</em> the date and time as text. So wrap it in <code>print( )</code>. Press <code>stamp()</code> in the picture: another tool from the same toolbox.',
            cell: { prog: () => null, values: [''], outOk: lines => lines.some(l => ASCTIME_RE.test(l)) || 'Print what time.asctime() returns: it looks like "Sun Dec  6 14:30:00 2026".', label: '# Type import time, then print the date and time:', ph: 'import time\nprint(…)', must: [/time\s*\.\s*asctime\s*\(\s*\)/, 'Right kind of output, but use time.asctime() for it.'], traps: [[/^(?![\s\S]*import\s+time)/, 'Python only knows time after import time.']], okMsg: '✓ that\'s the date and time', anchor: '#    time.asctime().' },
            check: c => has(c, /^\s*import\s+time\b/m) && has(c, /time\s*\.\s*asctime\s*\(\s*\)/) && c.outputs.some(l => ASCTIME_RE.test(l)),
          },
          {
            pts: 5, text: 'Write code using <code>import sys</code> that reads one line from the user (standard input) and prints it back using <code>sys.stdin.readline()</code>.',
            hint: '<code>sys.stdin.readline()</code> waits for one line of typing and returns it. This page can\'t wait for typing, so it takes the line from the <em>input() answer</em> box next to Run. Keep what it returns in a variable, then print that variable. (The line keeps its Enter at the end, so <code>print</code> shows an empty line after it; <code>.strip()</code> takes that off.)',
            cell: { prog: () => null, values: ['Hello Python'], outOk: lines => lines.filter(l => l.trim() === 'Hello Python').length >= 2 || 'The box types "Hello Python" for you. Your code should read it and print it back, so it shows twice: once as typed, once printed.', label: '# The box types "Hello Python" for you. Type import sys, read the line, print it:', ph: 'import sys\nline = sys.stdin.readline()\nprint(…)', must: [READLINE, 'It prints, but read the line with sys.stdin.readline().'], traps: [[/^(?![\s\S]*import\s+sys)/, 'Python only knows sys after import sys.'], [/\binput\s*\(/, 'This task asks for sys.stdin.readline(), not input().']], okMsg: '✓ read it and printed it back', anchor: '#    input() answer box next to Run.' },
            check: c => has(c, /^\s*import\s+sys\b/m) && has(c, READLINE) && printsRead(c.code),
          },
          {
            pts: 10, text: 'In your own words, what is a <strong>Module</strong> in Python? Give one example of a module used in this homework.',
            hint: 'You used two in Part B. What did <code>import</code> bring into your script, and who wrote those tools?',
            cell: { why: true, rows: 4, ok: s => s.length >= 15 && /\b(time|sys|math)\b/i.test(s) && MODULE_RE.test(s), label: '# What is a module? One example from this homework:', ph: 'A module is … For example, …', whyHint: 'Say what a module holds and how you get to use it, and name one module from this homework.', anchor: '#    module used in this homework. Write your answer as comments below.' },
            check: c => { const n = c.notes(6); return n.length >= 15 && /\b(time|sys|math)\b/i.test(n) && MODULE_RE.test(n); }, doneLabel: WHY,
          },
        ],
      },
      {
        id: 'q2', title: 'Converting Code to Functions & Recursion', var: 'age', vars: ['age'],
        setup: `age = 11\n\n${TICKET}\n\n${TOTAL}\n\n${FOREVER}`,
        init: () => 11,
        cellSetup: 'age = 11',
        fn: {
          functions: [
            { code: TICKET, args: ['130'] },
            { code: TOTAL, args: ['4'] },
            { code: FOREVER, args: ['3'] },
          ],
        },
        starter: `# Part A: Convert Code to a Function
#
# Here is a block of code that is inside a function:
#     if age >= 10 and age <= 13:
#         print('What is 13 + 49 + 84 + 155 + 97? A headache!')
#     else:
#         print('Huh?')

# 1. Rewrite this block as a function called age_check that takes one
#    parameter age.


# 2. Call your function three times: once with age = 11, once with age = 5,
#    and once with age = 13. Show the code, and write what each call prints
#    as comments.


# 3. Why is it useful to put this code inside a function instead of leaving
#    it as a bare block? Give one reason. Write your answer as comments below.


# Part B: Recursion
#
# Here is a recursive function:
#     def factorial(n):
#         if n <= 1:
#             return 1
#         return n * factorial(n - 1)
#
#     print("2! =", factorial(2))
#     print("3! =", factorial(3))
#     print("4! =", factorial(4))
#     print("5! =", factorial(5))

# 4. What does this program print? List all four lines of output.
#    Write your answer as comments below.


# 5. In your own words, what is a recursive function? Write your answer as
#    comments below.


# 6. What is the base case in this factorial function, and why is it
#    important? Write your answer as comments below.
`,
        tasks: [
          {
            pts: 15, text: `Here is a block of code that is inside a function:<pre>if age >= 10 and age <= 13:\n    print('${HEADACHE}')\nelse:\n    print('Huh?')</pre>Rewrite this block as a function called <code>age_check</code> that takes one parameter <code>age</code>.`,
            hint: 'Put <code>def age_check(age):</code> on top and indent the whole block one more step under it. Nothing happens until you call it. <code>ticket()</code> in the picture is the same shape with other numbers.',
            cell: { prog: v => (v >= 10 && v <= 13 ? HEADACHE : 'Huh?'), values: [11, 5, 10, 13, 9, 14], label: '# age is already set. Type the def, then one call: age_check(age)', ph: "def age_check(age):\n    if …:\n        print(…)\n    else:\n        print(…)\nage_check(age)", must: [/\bdef\s+age_check\s*\(\s*age\s*\)/, 'That prints the right thing, but write it as a function called age_check(age).'], anchor: '#    parameter age.' },
            check: c => has(c, DEF('age_check', 'age')) && inDef(c, 'age_check', /\bif\b/) && inDef(c, 'age_check', /\belse\s*:/) && inDef(c, 'age_check', /A headache!/) && inDef(c, 'age_check', /Huh\?/),
          },
          {
            pts: 10, text: 'Call your function three times: once with <code>age = 11</code>, once with <code>age = 5</code>, and once with <code>age = 13</code>. Show the code and state what each call prints.',
            hint: 'Three lines: <code>age_check(11)</code> and so on. The function prints by itself, so no <code>print( )</code> around the call: try <code>print(ticket(130))</code> in the shell to see the <code>None</code> you would get. Then write what each call printed as comments.',
            check: c => ['11', '5', '13'].every(n => calls(c, CALL('age_check', `(age\\s*=\\s*)?${n}`))) && inOrder(c.outputs, [HEADACHE, 'Huh?', HEADACHE]) && /headache/i.test(c.notes(2)) && /huh/i.test(c.notes(2)),
          },
          {
            pts: 5, text: 'Why is it useful to put this code inside a function instead of leaving it as a bare block? Give one reason.',
            hint: 'You just checked three ages. How many times did you write the <code>if</code>? What if you had to check thirty?',
            cell: { why: true, ok: s => s.length >= 15 && REUSE_RE.test(s), label: '# One reason a function beats a bare block:', ph: 'With a function I can …', whyHint: 'Say what a function lets you do that the bare block can\'t: think about checking many ages.', anchor: '#    it as a bare block? Give one reason. Write your answer as comments below.' },
            check: c => { const n = c.notes(3); return n.length >= 15 && REUSE_RE.test(n); }, doneLabel: WHY,
          },
          {
            pts: 10, text: `Here is a recursive function:<pre>${FACT}</pre>What does this program print? List all four lines of output.`,
            hint: 'Start small: <code>factorial(2)</code> is <code>2 * factorial(1)</code>, and <code>factorial(1)</code> is 1. Then each one builds on the one before. Press <code>total(4)</code> in the picture: it adds instead of multiplying.',
            cell: { why: true, rows: 4, tryCode: FACT, ok: FACT_OUT, label: '# Your guess first: all four lines it prints', ph: '2! = …\n3! = …\n4! = …\n5! = …', okMsg: '✓ that\'s it. Run it below to see.', whyHint: 'Not quite. Work out factorial(2) first, then use it for factorial(3), and so on. Run it below to check.', anchor: '#    Write your answer as comments below.' },
            check: c => FACT_OUT(c.notes(4)), doneLabel: 'listed',
          },
          {
            pts: 10, text: 'In your own words, what is a <strong>recursive function</strong>?',
            hint: 'Look at the last line of <code>factorial</code>. Which function does it call?',
            cell: { why: true, ok: s => s.length >= 15 && ITSELF_RE.test(s), label: '# What is a recursive function?', ph: 'A recursive function is a function that …', whyHint: 'Say what a recursive function calls.', anchor: '#    comments below.' },
            check: c => { const n = c.notes(5); return n.length >= 15 && ITSELF_RE.test(n); }, doneLabel: WHY,
          },
          {
            pts: 10, text: 'What is the <strong>base case</strong> in this factorial function, and why is it important?',
            hint: 'Find the line that returns an answer without calling <code>factorial</code> again. Then press <code>forever(3)</code> in the picture, or run the box below: it has no base case.',
            cell: { why: true, rows: 4, tryCode: NO_BASE, ok: s => s.length >= 15 && /\bn\s*<=\s*1\b|<=\s*1|\b1\b|one/i.test(s) && STOP_RE.test(s), label: '# The base case, and why it matters:', ph: 'The base case is … It is important because …', whyHint: 'Name the line (or the value of n) where factorial stops calling itself, and say what would happen without it.', anchor: '#    important? Write your answer as comments below.' },
            check: c => { const n = c.notes(6); return n.length >= 15 && /\bn\s*<=\s*1\b|<=\s*1|\b1\b|one/i.test(n) && STOP_RE.test(n); }, doneLabel: WHY,
          },
        ],
      },
      {
        id: 'q3', title: 'Bonus Challenge', bonus: true, var: 'n', vars: ['n'],
        setup: `n = 2\n\n${STAIRS}`,
        init: () => 2, cellSetup: 'n = 2',
        fn: { functions: [{ code: STAIRS, args: ['2'] }] },
        starter: `# Look at this recursive function:
#     def countdown(n):
#         if n <= 0:
#             print("Blastoff!")
#         else:
#             print(n)
#             countdown(n - 1)
#
#     countdown(3)

# 1. What does countdown(3) print? List every line in order.
#    Write your answer as comments below.


# 2. Explain in one or two sentences how the function keeps calling itself,
#    and what stops the recursion. Write your answer as comments below.
`,
        tasks: [
          {
            pts: 5, text: `Look at this recursive function:<pre>${COUNTDOWN}</pre>What does <code>countdown(3)</code> print? List every line in order.`,
            hint: 'Follow it call by call: <code>countdown(3)</code> prints 3 and calls <code>countdown(2)</code>, and so on. What happens when <code>n</code> reaches 0? Press <code>stairs(2)</code> in the picture.',
            cell: { why: true, rows: 3, tryCode: COUNTDOWN, ok: COUNT_OUT, label: '# Your guess first: every line, in order', ph: '…\n…\n…\n…', okMsg: '✓ that\'s it. Run it below to see.', whyHint: 'Not quite. Follow each call: what does it print, and which call does it make next? Run it below to check.', anchor: '#    Write your answer as comments below.' },
            check: c => COUNT_OUT(c.notes(1)), doneLabel: 'listed',
          },
          {
            pts: 5, text: 'Explain in one or two sentences how the function keeps calling itself, and what stops the recursion.',
            hint: 'Look at <code>countdown(n - 1)</code>: is the next call\'s number bigger or smaller? And which line makes no more calls?',
            cell: { why: true, ok: s => s.length >= 15 && /n\s*-\s*1|smaller|less|minus|lower|itself|again/i.test(s) && /\b0\b|zero|<=|base|blast|stop/i.test(s), label: '# How it keeps calling itself, and what stops it:', ph: 'Each time it calls countdown with … It stops when …', whyHint: 'Say what number each new call gets, and when the function stops calling itself.', anchor: '#    and what stops the recursion. Write your answer as comments below.' },
            check: c => { const n = c.notes(2); return n.length >= 15 && /n\s*-\s*1|smaller|less|minus|lower|itself|again/i.test(n) && /\b0\b|zero|<=|base|blast|stop/i.test(n); }, doneLabel: WHY,
          },
        ],
      },
    ],
  };
})();
