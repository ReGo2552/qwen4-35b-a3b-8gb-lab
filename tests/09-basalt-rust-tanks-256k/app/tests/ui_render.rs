//! Render smoke tests: every game state must draw without panicking, and an
//! undersized terminal must show a friendly notice instead of breaking.

use ratatui::backend::TestBackend;
use ratatui::Terminal;

use rust_tanks::game::engine::Engine;
use rust_tanks::game::types::{GameState, InputState};
use rust_tanks::ui::render;

fn temp_score_path(name: &str) -> std::path::PathBuf {
    std::env::temp_dir().join(format!(
        "rust_tanks_render_{name}_{}.json",
        std::process::id()
    ))
}

fn buffer_text(term: &Terminal<TestBackend>) -> String {
    let buf = term.backend().buffer();
    let mut out = String::new();
    for y in 0..buf.area.height {
        for x in 0..buf.area.width {
            out.push_str(buf[(x, y)].symbol());
        }
        out.push('\n');
    }
    out
}

#[test]
fn renders_every_state_at_normal_size() {
    let mut engine = Engine::new(42, 1, temp_score_path("states"));
    let mut term = Terminal::new(TestBackend::new(100, 30)).unwrap();

    // Title.
    term.draw(|f| render::draw(f, &engine)).unwrap();
    let text = buffer_text(&term);
    assert!(text.contains("T E R M I N A L"), "title screen missing");

    // Playing with some simulation history.
    engine.start_game(1);
    for _ in 0..200 {
        engine.tick(33, &InputState::default());
    }
    term.draw(|f| render::draw(f, &engine)).unwrap();
    let text = buffer_text(&term);
    assert!(text.contains("STAGE"), "HUD missing");

    // Paused.
    for _ in 0..15 {
        engine.tick(33, &InputState::default());
    }
    engine.tick(
        33,
        &InputState {
            pause: true,
            ..InputState::default()
        },
    );
    assert_eq!(engine.state, GameState::Paused);
    term.draw(|f| render::draw(f, &engine)).unwrap();
    assert!(buffer_text(&term).contains("PAUSED"));

    // Game over via base destruction.
    for _ in 0..15 {
        engine.tick(33, &InputState::default()); // input grace
    }
    engine.tick(
        33,
        &InputState {
            pause: true,
            ..InputState::default()
        },
    );
    assert_eq!(engine.state, GameState::Playing);
    engine.map.set_tile(
        rust_tanks::game::types::Pos::new(12, 24),
        rust_tanks::game::map::Tile::Empty,
    );
    engine.bullets.push(rust_tanks::game::entities::Bullet::new(
        rust_tanks::game::entities::BulletOwner::Enemy(1),
        rust_tanks::game::types::Pos::new(12, 22),
        rust_tanks::game::types::Dir::Down,
        3,
        false,
    ));
    for _ in 0..80 {
        engine.tick(33, &InputState::default());
    }
    assert_eq!(engine.state, GameState::GameOver);
    term.draw(|f| render::draw(f, &engine)).unwrap();
    assert!(buffer_text(&term).contains("GAME OVER"));
}

#[test]
fn small_terminal_shows_notice_not_garbage() {
    let engine = Engine::new(42, 1, temp_score_path("small"));
    let mut term = Terminal::new(TestBackend::new(40, 15)).unwrap();
    term.draw(|f| render::draw(f, &engine)).unwrap();
    let text = buffer_text(&term);
    assert!(text.contains("too small"), "expected size notice");
    assert!(text.contains("76x26"), "expected required size");
}

#[test]
fn hud_shows_score_and_lives() {
    let mut engine = Engine::new(42, 1, temp_score_path("hud"));
    engine.start_game(1);
    engine.score = 1500;
    let mut term = Terminal::new(TestBackend::new(100, 30)).unwrap();
    term.draw(|f| render::draw(f, &engine)).unwrap();
    let text = buffer_text(&term);
    assert!(text.contains("1500"), "score must be visible");
    assert!(text.contains("LIVES"), "lives must be visible");
}
