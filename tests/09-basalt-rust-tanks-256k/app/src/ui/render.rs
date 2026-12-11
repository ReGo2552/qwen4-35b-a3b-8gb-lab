//! Field + HUD rendering.
//!
//! Geometry: every tile is drawn as 2 columns x 1 row so tanks and blocks
//! keep a square-ish look in a monospace terminal.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use ratatui::style::{Color, Style};
use ratatui::widgets::{Block, Borders, Widget};
use ratatui::Frame;

use crate::game::engine::Engine;
use crate::game::entities::{EnemyKind, PowerUpKind};
use crate::game::map::{GameMap, Tile};
use crate::game::types::Dir;

use crate::ui::screens;

/// Tiles per row/column of the battlefield.
pub const FIELD_W: u16 = 52;
pub const FIELD_H: u16 = 26;
/// HUD panel width in columns.
pub const HUD_W: u16 = 24;
/// Smallest terminal that fits the layout.
pub const MIN_W: u16 = FIELD_W + HUD_W;
pub const MIN_H: u16 = FIELD_H;

// Calm tactical palette: dark field, muted metals, one gold accent.
const COL_FIELD_BG: Color = Color::Rgb(14, 16, 18);
const COL_BORDER: Color = Color::Rgb(64, 70, 76);
const COL_TEXT: Color = Color::Rgb(168, 172, 176);
const COL_TEXT_DIM: Color = Color::Rgb(110, 116, 122);
const COL_ACCENT: Color = Color::Rgb(212, 176, 84);

const COL_BRICK: Color = Color::Rgb(176, 106, 72);
const COL_BRICK_CRACKED: Color = Color::Rgb(118, 74, 54);
const COL_STEEL: Color = Color::Rgb(158, 164, 172);
const COL_WATER: Color = Color::Rgb(72, 112, 160);
const COL_BUSH: Color = Color::Rgb(84, 128, 84);
const COL_ICE: Color = Color::Rgb(156, 196, 208);
const COL_BASE: Color = Color::Rgb(212, 176, 84);
const COL_BASE_DEAD: Color = Color::Rgb(122, 60, 56);

const COL_PLAYER: Color = Color::Rgb(126, 196, 126);
const COL_SHIELD: Color = Color::Rgb(232, 232, 214);
const COL_BULLET_PLAYER: Color = Color::Rgb(232, 226, 178);
const COL_BULLET_ENEMY: Color = Color::Rgb(226, 156, 96);
const COL_POWERUP: Color = Color::Rgb(226, 206, 120);
const COL_EXPLOSION: Color = Color::Rgb(228, 148, 66);
const COL_EXPLOSION_SMALL: Color = Color::Rgb(186, 148, 110);
const COL_FROZEN: Color = Color::Rgb(140, 176, 214);
const COL_MARKED: Color = Color::Rgb(235, 235, 235);

fn enemy_color(kind: EnemyKind, hp: u8) -> Color {
    match kind {
        EnemyKind::Basic => Color::Rgb(188, 188, 188),
        EnemyKind::Fast => Color::Rgb(214, 190, 96),
        EnemyKind::Power => Color::Rgb(192, 124, 178),
        EnemyKind::Armored => match hp {
            4 => Color::Rgb(126, 180, 126),
            3 => Color::Rgb(206, 192, 96),
            2 => Color::Rgb(210, 150, 84),
            _ => Color::Rgb(200, 96, 84),
        },
    }
}

/// Two-column sprite for a tank facing `dir` (barrel on the facing side).
fn tank_sprite(dir: Dir) -> [&'static str; 2] {
    match dir {
        Dir::Up => ["^", "\u{2588}"],
        Dir::Down => ["v", "\u{2588}"],
        Dir::Left => ["<", "\u{2588}"],
        Dir::Right => ["\u{2588}", ">"],
    }
}

fn tile_style(tile: Tile, engine: &Engine) -> ([&'static str; 2], Color) {
    let (glyphs, color) = match tile {
        Tile::Empty => return ([" ", " "], COL_FIELD_BG),
        Tile::Brick(2) => (["#", "#"], COL_BRICK),
        Tile::Brick(_) => (["#", "."], COL_BRICK_CRACKED),
        Tile::Steel => (["=", "="], COL_STEEL),
        Tile::Water => (["~", "~"], COL_WATER),
        Tile::Bush => (["*", "*"], COL_BUSH),
        Tile::Ice => ([".", "."], COL_ICE),
        Tile::Base => {
            if engine.base_destroyed {
                (["x", "x"], COL_BASE_DEAD)
            } else {
                (["/", "\\"], COL_BASE)
            }
        }
    };
    (glyphs, color)
}

fn powerup_glyph(kind: PowerUpKind) -> [&'static str; 2] {
    match kind {
        PowerUpKind::Star => ["*", "*"],
        PowerUpKind::Helmet => ["H", "H"],
        PowerUpKind::Timer => ["T", "T"],
        PowerUpKind::Shovel => ["S", "S"],
        PowerUpKind::Grenade => ["G", "G"],
        PowerUpKind::ExtraLife => ["+", "+"],
    }
}

/// Draw a two-column sprite into the buffer at tile coordinates.
fn put_tile(buf: &mut Buffer, ox: u16, oy: u16, tx: u32, ty: u32, glyphs: [&str; 2], style: Style) {
    let x = ox + tx as u16 * 2;
    let y = oy + ty as u16;
    if x + 1 < buf.area.width && y < buf.area.height {
        buf.set_stringn(x, y, glyphs[0], 1, style);
        buf.set_stringn(x + 1, y, glyphs[1], 1, style);
    }
}

fn draw_terrain(buf: &mut Buffer, ox: u16, oy: u16, map: &GameMap, engine: &Engine, bushes: bool) {
    for y in 0..map.h {
        for x in 0..map.w {
            let tile = map.tile(crate::game::types::Pos::new(x, y));
            if tile.is_bush() != bushes {
                continue;
            }
            let (glyphs, color) = tile_style(tile, engine);
            put_tile(buf, ox, oy, x, y, glyphs, Style::default().fg(color));
        }
    }
}

pub fn draw(frame: &mut Frame, engine: &Engine) {
    let size = frame.area();
    // Paint the whole area with the field background first.
    frame
        .buffer_mut()
        .set_style(size, Style::default().bg(COL_FIELD_BG));

    if size.width < MIN_W || size.height < MIN_H {
        screens::draw_too_small(frame, size, MIN_W, MIN_H);
        return;
    }

    let total_w = FIELD_W + HUD_W;
    let ox = size.width.saturating_sub(total_w) / 2;
    let oy = size.height.saturating_sub(FIELD_H) / 2;
    let field = Rect::new(ox, oy, FIELD_W, FIELD_H);
    let hud = Rect::new(ox + FIELD_W, oy, HUD_W, size.height.saturating_sub(oy));

    draw_field(frame.buffer_mut(), field, engine);
    draw_hud(frame.buffer_mut(), hud, engine);

    if engine.state != crate::game::types::GameState::Playing {
        screens::draw_overlay(frame, field, engine);
    }
}

fn draw_field(buf: &mut Buffer, field: Rect, engine: &Engine) {
    let (ox, oy) = (field.x, field.y);

    // Terrain (bushes come later so they can hide tanks).
    draw_terrain(buf, ox, oy, &engine.map, engine, false);

    // Power-ups (blink slowly).
    let blink = (engine.tick_count / 8).is_multiple_of(2);
    for p in &engine.powerups {
        let glyphs = powerup_glyph(p.kind);
        let color = if blink { COL_POWERUP } else { COL_TEXT_DIM };
        put_tile(
            buf,
            ox,
            oy,
            p.pos.x,
            p.pos.y,
            glyphs,
            Style::default().fg(color),
        );
    }

    // Enemy tanks.
    let frozen = engine.freeze_ticks > 0;
    for e in &engine.enemies {
        let mut color = enemy_color(e.kind, e.hp);
        if frozen {
            color = COL_FROZEN;
        } else if e.marked && (engine.tick_count / 6).is_multiple_of(2) {
            color = COL_MARKED;
        }
        let sprite = tank_sprite(e.dir);
        put_tile(
            buf,
            ox,
            oy,
            e.pos.x,
            e.pos.y,
            sprite,
            Style::default().fg(color).bg(COL_FIELD_BG),
        );
    }

    // Player tank.
    if let Some(p) = &engine.player {
        let shielded = p.shield_ticks > 0;
        let color = if shielded && p.age / 3 % 2 == 0 {
            COL_SHIELD
        } else {
            COL_PLAYER
        };
        let sprite = tank_sprite(p.dir);
        put_tile(
            buf,
            ox,
            oy,
            p.pos.x,
            p.pos.y,
            sprite,
            Style::default().fg(color).bg(COL_FIELD_BG),
        );
    }

    // Bullets.
    for b in &engine.bullets {
        let color = match b.owner {
            crate::game::entities::BulletOwner::Player => COL_BULLET_PLAYER,
            crate::game::entities::BulletOwner::Enemy(_) => COL_BULLET_ENEMY,
        };
        let t = b.tile();
        put_tile(
            buf,
            ox,
            oy,
            t.x,
            t.y,
            ["o", " "],
            Style::default().fg(color).bg(COL_FIELD_BG),
        );
    }

    // Bushes on top: real concealment.
    draw_terrain(buf, ox, oy, &engine.map, engine, true);

    // Explosions.
    for fx in &engine.effects {
        let (glyphs, color) = if fx.big {
            (["*", "*"], COL_EXPLOSION)
        } else {
            ([".", "."], COL_EXPLOSION_SMALL)
        };
        put_tile(
            buf,
            ox,
            oy,
            fx.pos.x,
            fx.pos.y,
            glyphs,
            Style::default().fg(color).bg(COL_FIELD_BG),
        );
    }
}

fn hud_line(buf: &mut Buffer, hud: Rect, row: u16, text: &str, style: Style) {
    if row < hud.height {
        buf.set_stringn(hud.x, hud.y + row, text, hud.width as usize, style);
    }
}

fn draw_hud(buf: &mut Buffer, hud: Rect, engine: &Engine) {
    let base = Style::default().fg(COL_TEXT);
    let dim = Style::default().fg(COL_TEXT_DIM);
    let accent = Style::default().fg(COL_ACCENT);

    // Frame around the panel.
    Block::default()
        .borders(Borders::ALL)
        .border_style(Style::default().fg(COL_BORDER))
        .render(hud, buf);

    let mut row = 1u16;
    hud_line(
        buf,
        hud,
        row,
        &format!(
            " STAGE {}/{} ",
            engine.stage,
            crate::game::engine::TOTAL_STAGES
        ),
        accent,
    );
    row += 2;

    hud_line(buf, hud, row, " ENEMIES", dim);
    row += 1;
    // Remaining enemies as a small grid, 10 per row.
    let remaining = engine.remaining_enemies();
    let mut left = remaining;
    while left > 0 && row + 1 < hud.height {
        let n = left.min(10);
        hud_line(buf, hud, row, &"*".repeat(n), base);
        left -= n;
        row += 1;
    }
    if remaining == 0 {
        hud_line(buf, hud, row, " none", dim);
        row += 1;
    }
    row += 1;

    let lives = engine.lives.min(9);
    hud_line(
        buf,
        hud,
        row,
        &format!(
            " LIVES  {} ",
            if lives == 9 {
                "+".to_string()
            } else {
                lives.to_string()
            }
        ),
        base,
    );
    row += 1;
    let gun = engine.player.as_ref().map_or(0, |p| p.gun_level);
    hud_line(buf, hud, row, &format!(" GUN    {}/3 ", gun), base);
    row += 1;
    hud_line(
        buf,
        hud,
        row,
        &format!(" SCORE  {:>6} ", engine.score),
        accent,
    );
    row += 1;
    hud_line(
        buf,
        hud,
        row,
        &format!(" BEST   {:>6} ", engine.high_score.max(engine.score)),
        accent,
    );
    row += 2;

    // Active effect timers.
    let mut timer_row = row;
    if let Some(p) = &engine.player {
        if p.shield_ticks > 0 {
            hud_line(
                buf,
                hud,
                timer_row,
                &format!(" SHIELD {:>3}s ", (p.shield_ticks * 33) / 1000 + 1),
                base,
            );
            timer_row += 1;
        }
    }
    if engine.freeze_ticks > 0 {
        hud_line(
            buf,
            hud,
            timer_row,
            &format!(" FREEZE {:>3}s ", (engine.freeze_ticks * 33) / 1000 + 1),
            base,
        );
        timer_row += 1;
    }
    if engine.shovel_timer > 0 {
        hud_line(
            buf,
            hud,
            timer_row,
            &format!(" BASE+  {:>3}s ", (engine.shovel_timer * 33) / 1000 + 1),
            base,
        );
    }

    // Key hints at the bottom of the panel.
    let hint_y = hud.height.saturating_sub(6);
    hud_line(buf, hud, hint_y, " WASD/arrows move", dim);
    hud_line(buf, hud, hint_y + 1, " SPACE   fire", dim);
    hud_line(buf, hud, hint_y + 2, " P pause R restart", dim);
    hud_line(buf, hud, hint_y + 3, " Q/Esc  quit", dim);
}
