//! Full-area screens: title, pause, stage clear, game over, victory, and the
//! small-terminal notice.

use ratatui::layout::{Alignment, Rect};
use ratatui::style::{Color, Style};
use ratatui::text::{Line, Span};
use ratatui::widgets::{Block, Borders, Clear, Paragraph};
use ratatui::Frame;

use crate::game::engine::Engine;
use crate::game::types::GameState;

const COL_BG: Color = Color::Rgb(20, 23, 26);
const COL_BORDER: Color = Color::Rgb(88, 96, 104);
const COL_TEXT: Color = Color::Rgb(188, 192, 196);
const COL_DIM: Color = Color::Rgb(122, 128, 134);
const COL_ACCENT: Color = Color::Rgb(212, 176, 84);

fn overlay_block(title: Option<&str>) -> Block<'_> {
    let mut block = Block::default()
        .style(Style::default().bg(COL_BG))
        .borders(Borders::ALL)
        .border_style(Style::default().fg(COL_BORDER));
    if let Some(title) = title {
        block = block.title(Span::styled(
            format!(" {title} "),
            Style::default().fg(COL_ACCENT),
        ));
    }
    block
}

fn centered_panel(frame: &mut Frame, area: Rect, title: Option<&str>, lines: Vec<Line>) {
    // Keep the panel comfortably inside the battlefield area.
    let panel = Rect {
        x: area.x + 4,
        y: area.y + 3,
        width: area.width.saturating_sub(8),
        height: area.height.saturating_sub(6),
    };
    frame.render_widget(Clear, panel);
    let paragraph = Paragraph::new(lines)
        .alignment(Alignment::Center)
        .block(overlay_block(title));
    frame.render_widget(paragraph, panel);
}

fn line(text: &str, style: Style) -> Line<'_> {
    Line::from(Span::styled(text, style))
}

fn blank() -> Line<'static> {
    Line::from("")
}

pub fn draw_overlay(frame: &mut Frame, field: Rect, engine: &Engine) {
    match engine.state {
        GameState::Title => draw_title(frame, field, engine),
        GameState::Paused => draw_paused(frame, field),
        GameState::StageClear => draw_stage_clear(frame, field, engine),
        GameState::GameOver => draw_end(frame, field, engine, false),
        GameState::Victory => draw_end(frame, field, engine, true),
        GameState::Playing => {}
    }
}

fn draw_title(frame: &mut Frame, field: Rect, engine: &Engine) {
    let dim = Style::default().fg(COL_DIM);
    let text = Style::default().fg(COL_TEXT);
    let accent = Style::default().fg(COL_ACCENT);
    let select = format!(
        "  stage select:  <  {}  >   (left/right)  ",
        engine.selected_stage
    );
    let lines = vec![
        blank(),
        line("T E R M I N A L   T A N K S", accent),
        line("a battle city tribute", dim),
        blank(),
        line(&select, text),
        blank(),
        line("ENTER / SPACE  - start", text),
        line("WASD or arrows  - move", dim),
        line("SPACE  - fire      P  - pause", dim),
        line("Q / ESC  - quit", dim),
        blank(),
    ];
    centered_panel(frame, field, Some("TITLE"), lines);
}

fn draw_paused(frame: &mut Frame, field: Rect) {
    let text = Style::default().fg(COL_TEXT);
    let lines = vec![
        blank(),
        line("PAUSED", Style::default().fg(COL_ACCENT)),
        blank(),
        line("P  - resume", text),
        line("R  - restart stage", text),
        line("Q  - quit", text),
        blank(),
    ];
    centered_panel(frame, field, None, lines);
}

fn draw_stage_clear(frame: &mut Frame, field: Rect, engine: &Engine) {
    let text = Style::default().fg(COL_TEXT);
    let title = format!("STAGE {} CLEARED", engine.stage);
    let score = format!("score: {}", engine.score);
    let lines = vec![
        blank(),
        line(&title, Style::default().fg(COL_ACCENT)),
        blank(),
        line(&score, text),
        blank(),
        line("ENTER  - continue", text),
        blank(),
    ];
    centered_panel(frame, field, None, lines);
}

fn draw_end(frame: &mut Frame, field: Rect, engine: &Engine, victory: bool) {
    let text = Style::default().fg(COL_TEXT);
    let title = if victory { "VICTORY" } else { "GAME OVER" };
    let score = format!("score: {}", engine.score);
    let best = format!("best:  {}", engine.high_score.max(engine.score));
    let mut lines = vec![
        blank(),
        line(
            if victory {
                "ALL STAGES CLEARED"
            } else {
                "THE BASE HAS FALLEN"
            },
            Style::default().fg(COL_ACCENT),
        ),
        blank(),
        line(&score, text),
        line(&best, text),
        blank(),
        line("R / ENTER  - play again", text),
        line("Q / ESC    - quit", text),
        blank(),
    ];
    if victory {
        lines.insert(1, line("the city is saved", Style::default().fg(COL_DIM)));
    }
    centered_panel(frame, field, Some(title), lines);
}

pub fn draw_too_small(frame: &mut Frame, area: Rect, min_w: u16, min_h: u16) {
    let need = format!("need at least {}x{} characters", min_w, min_h);
    let current = format!(
        "current: {}x{}",
        area.width.saturating_sub(2),
        area.height.saturating_sub(2)
    );
    let lines = vec![
        blank(),
        line("terminal too small", Style::default().fg(COL_ACCENT)),
        blank(),
        line(&need, Style::default().fg(COL_TEXT)),
        line(&current, Style::default().fg(COL_DIM)),
        blank(),
        line("resize the window to play", Style::default().fg(COL_DIM)),
        blank(),
    ];
    let panel = Rect {
        x: 0,
        y: 0,
        width: area.width,
        height: area.height.min(12),
    };
    frame.render_widget(Clear, panel);
    let paragraph = Paragraph::new(lines).alignment(Alignment::Center).block(
        Block::default()
            .borders(Borders::ALL)
            .border_style(Style::default().fg(COL_BORDER)),
    );
    frame.render_widget(paragraph, panel);
}
