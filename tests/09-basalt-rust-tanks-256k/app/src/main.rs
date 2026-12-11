//! Terminal Tanks: CLI parsing, safe terminal setup, and the main loop.
//!
//! Game logic lives in the `rust_tanks::game` module and never touches the
//! terminal; this file is the only place that reads keys and draws frames.

use std::io::{self, Write};
use std::process::ExitCode;
use std::time::{Duration, Instant};

use crossterm::event::{self, Event, KeyCode, KeyEvent, KeyEventKind};
use crossterm::terminal;
use crossterm::{cursor, execute, queue};
use ratatui::backend::CrosstermBackend;
use ratatui::Terminal;

use rust_tanks::game::engine::{Engine, TOTAL_STAGES};
use rust_tanks::game::types::{Dir, InputState};
use rust_tanks::ui::render;

/// Window after which a held direction key is considered released, when the
/// terminal does not send key-release events (the common case). OS key
/// auto-repeat keeps extending the window, so holding a key keeps moving.
const DIR_HOLD_WINDOW: Duration = Duration::from_millis(180);
/// Ignore repeated presses of action keys (P/R/Q) within this window.
const ACTION_DEBOUNCE: Duration = Duration::from_millis(250);

struct Config {
    stage: u32,
    seed: u64,
    fps: u64,
}

const USAGE: &str = "\
rust_tanks - terminal Battle City style tank game

USAGE:
    rust_tanks [OPTIONS]

OPTIONS:
    --stage <1..5>   starting stage (default: 1)
    --seed <NUM>     simulation seed for a reproducible run
    --fps <20..60>   render rate (default: 30)
    -h, --help       print this help
";

fn parse_args(args: impl Iterator<Item = String>) -> Result<Config, String> {
    let mut cfg = Config {
        stage: 1,
        seed: 0,
        fps: 30,
    };
    let mut seed_given = false;
    let mut iter = args;
    while let Some(arg) = iter.next() {
        let mut value = || iter.next().ok_or_else(|| format!("{arg} expects a value"));
        match arg.as_str() {
            "-h" | "--help" => {
                print!("{USAGE}");
                std::process::exit(0);
            }
            "--stage" => {
                let raw = value()?;
                cfg.stage = raw
                    .parse::<u32>()
                    .map_err(|_| format!("--stage expects a number, got '{raw}'"))?;
                if !(1..=TOTAL_STAGES).contains(&cfg.stage) {
                    return Err(format!(
                        "--stage must be 1..={TOTAL_STAGES}, got {}",
                        cfg.stage
                    ));
                }
            }
            "--seed" => {
                let raw = value()?;
                cfg.seed = raw
                    .parse::<u64>()
                    .map_err(|_| format!("--seed expects a number, got '{raw}'"))?;
                seed_given = true;
            }
            "--fps" => {
                let raw = value()?;
                cfg.fps = raw
                    .parse::<u64>()
                    .map_err(|_| format!("--fps expects a number, got '{raw}'"))?;
                if !(20..=60).contains(&cfg.fps) {
                    return Err(format!("--fps must be 20..=60, got {}", cfg.fps));
                }
            }
            other => return Err(format!("unknown argument '{other}'\n\n{USAGE}")),
        }
    }
    if !seed_given {
        // Vary between runs unless a seed is given; --seed makes it exact.
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos() as u64)
            .unwrap_or(0x5EED);
        cfg.seed ^= nanos;
    }
    Ok(cfg)
}

/// Restore the terminal no matter what (also used from the panic hook).
fn restore_terminal() {
    let mut out = io::stdout();
    let _ = queue!(&mut out, terminal::LeaveAlternateScreen, cursor::Show);
    let _ = out.flush();
    let _ = terminal::disable_raw_mode();
}

fn install_panic_hook() {
    let default = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        restore_terminal();
        default(info);
    }));
}

fn setup_terminal() -> io::Result<Terminal<CrosstermBackend<io::Stdout>>> {
    let mut out = io::stdout();
    execute!(&mut out, terminal::EnterAlternateScreen, cursor::Hide)?;
    terminal::enable_raw_mode()?;
    Terminal::new(CrosstermBackend::new(io::stdout()))
}

/// Translates raw crossterm events into game input without requiring key
/// release events (plain terminals never send them).
struct InputTracker {
    held_dir: Option<Dir>,
    hold_deadline: Instant,
    action_last: Vec<(char, Instant)>,
}

impl InputTracker {
    fn new() -> Self {
        Self {
            held_dir: None,
            hold_deadline: Instant::now(),
            action_last: Vec::new(),
        }
    }

    fn set_dir(&mut self, dir: Dir) {
        self.held_dir = Some(dir);
        self.hold_deadline = Instant::now() + DIR_HOLD_WINDOW;
    }

    /// True when this is the first press of `key` within the debounce window
    /// (protects pause/restart/quit from OS auto-repeat).
    fn action_fresh(&mut self, key: char) -> bool {
        let now = Instant::now();
        self.action_last
            .retain(|(_, t)| now.duration_since(*t) < ACTION_DEBOUNCE * 4);
        if let Some((_, last)) = self.action_last.iter_mut().find(|(k, _)| *k == key) {
            if now.duration_since(*last) < ACTION_DEBOUNCE {
                return false;
            }
            *last = now;
            return true;
        }
        self.action_last.push((key, now));
        true
    }

    fn held(&mut self) -> Option<Dir> {
        if self.held_dir.is_some() && Instant::now() > self.hold_deadline {
            self.held_dir = None;
        }
        self.held_dir
    }
}

fn handle_key(key: KeyEvent, tracker: &mut InputTracker, input: &mut InputState) {
    // Some terminals report both Press and Repeat; treat repeats as presses
    // for movement/fire, but debounce discrete actions.
    if !matches!(key.kind, KeyEventKind::Press | KeyEventKind::Repeat) {
        return;
    }
    match key.code {
        KeyCode::Up | KeyCode::Char('w') | KeyCode::Char('W') => tracker.set_dir(Dir::Up),
        KeyCode::Down | KeyCode::Char('s') | KeyCode::Char('S') => tracker.set_dir(Dir::Down),
        KeyCode::Left | KeyCode::Char('a') | KeyCode::Char('A') => tracker.set_dir(Dir::Left),
        KeyCode::Right | KeyCode::Char('d') | KeyCode::Char('D') => tracker.set_dir(Dir::Right),
        KeyCode::Char(' ') | KeyCode::Enter => input.fire = true,
        KeyCode::Char('p') | KeyCode::Char('P') => {
            input.pause = tracker.action_fresh('p');
        }
        KeyCode::Char('r') | KeyCode::Char('R') => {
            input.restart = tracker.action_fresh('r');
        }
        KeyCode::Char('q') | KeyCode::Char('Q') => {
            input.quit = tracker.action_fresh('q');
        }
        KeyCode::Esc => input.quit = true,
        _ => {}
    }
}

fn run(cfg: Config) -> io::Result<()> {
    install_panic_hook();
    let mut terminal = setup_terminal()?;
    let result = game_loop(&mut terminal, cfg);
    restore_terminal();
    result
}

fn game_loop(terminal: &mut Terminal<CrosstermBackend<io::Stdout>>, cfg: Config) -> io::Result<()> {
    let mut engine = Engine::new(cfg.seed, cfg.stage, "scores.json");
    let mut tracker = InputTracker::new();
    let frame_time = Duration::from_millis(1000 / cfg.fps);
    let mut last_frame = Instant::now();

    loop {
        let mut input = InputState::default();

        // Drain every pending event for this frame.
        while event::poll(Duration::from_millis(1))? {
            match event::read()? {
                Event::Key(key) => handle_key(key, &mut tracker, &mut input),
                Event::Resize(_, _) => {}
                _ => {}
            }
            if input.quit {
                return Ok(());
            }
        }
        // Direction state is resolved after events so fresh presses count.
        input.dir = tracker.held();

        let now = Instant::now();
        let dt = now.duration_since(last_frame).as_millis() as u64;
        last_frame = now;
        engine.tick(dt, &input);

        terminal.draw(|frame| render::draw(frame, &engine))?;

        let elapsed = last_frame.elapsed();
        if elapsed < frame_time {
            std::thread::sleep(frame_time - elapsed);
        }
    }
}

fn main() -> ExitCode {
    let cfg = match parse_args(std::env::args().skip(1)) {
        Ok(cfg) => cfg,
        Err(msg) => {
            let stderr = io::stderr();
            let mut lock = stderr.lock();
            let _ = writeln!(lock, "{msg}");
            return ExitCode::FAILURE;
        }
    };
    match run(cfg) {
        Ok(()) => ExitCode::SUCCESS,
        Err(err) => {
            let stderr = io::stderr();
            let mut lock = stderr.lock();
            let _ = writeln!(lock, "terminal error: {err}");
            ExitCode::FAILURE
        }
    }
}
