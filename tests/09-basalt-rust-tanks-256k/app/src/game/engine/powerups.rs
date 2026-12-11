//! Power-up pickup and effects, plus the global effect/shovel/freeze timers.

use super::Engine;
use crate::game::entities::{speeds, Effect, Enemy, PowerUp, PowerUpKind};
use crate::game::map::Tile;
use crate::game::types::Pos;

const POWERUP_TTL_TICKS: u32 = 450;

impl Engine {
    pub(super) fn update_powerups(&mut self) {
        for p in &mut self.powerups {
            p.ttl = p.ttl.saturating_sub(1);
        }
        self.powerups.retain(|p| p.ttl > 0);
        let Some(player) = &self.player else {
            return;
        };
        let pos = player.pos;
        if let Some(idx) = self.powerups.iter().position(|p| p.pos == pos) {
            let kind = self.powerups.remove(idx).kind;
            self.apply_powerup(kind);
        }
    }

    fn apply_powerup(&mut self, kind: PowerUpKind) {
        match kind {
            PowerUpKind::Star => {
                if let Some(p) = &mut self.player {
                    p.gun_level = (p.gun_level + 1).min(3);
                }
            }
            PowerUpKind::Helmet => {
                if let Some(p) = &mut self.player {
                    p.shield_ticks = p.shield_ticks.max(speeds::HELMET_TICKS);
                }
            }
            PowerUpKind::Timer => {
                self.freeze_ticks = speeds::FREEZE_TICKS;
            }
            PowerUpKind::Shovel => {
                if self.shovel_timer == 0 && !self.base_destroyed {
                    self.shovel_saved.clear();
                    for pos in self.map.base_neighbors() {
                        let original = self.map.tile(pos);
                        if matches!(original, Tile::Brick(_)) {
                            self.shovel_saved.push((pos, original));
                            self.map.set_tile(pos, Tile::Steel);
                        }
                    }
                }
                self.shovel_timer = speeds::SHOVEL_TICKS;
            }
            PowerUpKind::Grenade => {
                let kills: Vec<Enemy> = std::mem::take(&mut self.enemies);
                for enemy in &kills {
                    self.effects.push(Effect {
                        pos: enemy.pos,
                        ticks_left: speeds::EXPLOSION_TICKS,
                        big: true,
                    });
                }
                for enemy in kills {
                    self.score += enemy.kind.score();
                }
            }
            PowerUpKind::ExtraLife => {
                self.lives += 1;
            }
        }
    }

    pub(super) fn update_timers(&mut self) {
        if self.freeze_ticks > 0 {
            self.freeze_ticks -= 1;
        }
        if self.shovel_timer > 0 {
            self.shovel_timer -= 1;
            if self.shovel_timer == 0 {
                for (pos, original) in self.shovel_saved.drain(..) {
                    self.map.set_tile(pos, original);
                }
            }
        }
    }

    pub(super) fn update_effects(&mut self) {
        for e in &mut self.effects {
            e.ticks_left = e.ticks_left.saturating_sub(1);
        }
        self.effects.retain(|e| e.ticks_left > 0);
    }

    pub(super) fn drop_powerup(&mut self, near: Pos) {
        let mut candidates: Vec<Pos> = Vec::new();
        for y in 0..self.map.h {
            for x in 0..self.map.w {
                let pos = Pos::new(x, y);
                if self.map.tile(pos).blocks_tanks() || pos == near {
                    continue;
                }
                if self.enemies.iter().any(|e| e.pos == pos) {
                    continue;
                }
                candidates.push(pos);
            }
        }
        if candidates.is_empty() {
            return;
        }
        let idx = self.rng.index(candidates.len());
        let kind = PowerUpKind::ALL[self.rng.index(PowerUpKind::ALL.len())];
        self.powerups.push(PowerUp {
            kind,
            pos: candidates[idx],
            ttl: POWERUP_TTL_TICKS,
        });
    }
}
