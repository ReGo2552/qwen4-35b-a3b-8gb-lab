//! Bullet movement and all collisions: terrain, tanks, bullet-vs-bullet,
//! enemy damage, player death, and base destruction.

use super::Engine;
use crate::game::entities::{speeds, BulletOwner, Effect, Player};
use crate::game::map::Tile;
use crate::game::types::GameState;

const END_DELAY_TICKS: u32 = 45;

impl Engine {
    pub(super) fn update_bullets(&mut self) {
        let mut dead: Vec<usize> = Vec::new();
        for i in 0..self.bullets.len() {
            let steps = self.bullets[i].speed;
            let (dx, dy) = self.bullets[i].dir.delta();
            let mut consumed = false;
            for _ in 0..steps {
                self.bullets[i].qx += dx;
                self.bullets[i].qy += dy;
                if self.bullets[i].out_of_bounds(self.map.w, self.map.h) {
                    consumed = true;
                    break;
                }
                if self.hit_terrain(i) || self.hit_tanks(i) {
                    consumed = true;
                    break;
                }
            }
            if consumed {
                dead.push(i);
            }
        }
        for i in dead.into_iter().rev() {
            self.bullets.remove(i);
        }
    }

    /// Terrain collision for bullet `i`; returns true when consumed.
    fn hit_terrain(&mut self, i: usize) -> bool {
        let tile_pos = self.bullets[i].tile();
        let pierces = self.bullets[i].pierces_steel;
        match self.map.tile(tile_pos) {
            Tile::Brick(hp) => {
                let next = if hp > 1 {
                    Tile::Brick(hp - 1)
                } else {
                    Tile::Empty
                };
                self.map.set_tile(tile_pos, next);
                self.effects.push(Effect {
                    pos: tile_pos,
                    ticks_left: speeds::EXPLOSION_TICKS / 2,
                    big: false,
                });
                true
            }
            Tile::Steel => {
                if pierces {
                    self.map.set_tile(tile_pos, Tile::Empty);
                    self.effects.push(Effect {
                        pos: tile_pos,
                        ticks_left: speeds::EXPLOSION_TICKS / 2,
                        big: false,
                    });
                }
                true
            }
            Tile::Base => {
                self.destroy_base();
                true
            }
            _ => false,
        }
    }

    /// Tank collision for bullet `i`; returns true when consumed.
    fn hit_tanks(&mut self, i: usize) -> bool {
        let tile_pos = self.bullets[i].tile();
        match self.bullets[i].owner {
            BulletOwner::Player => {
                if let Some(idx) = self.enemies.iter().position(|e| e.pos == tile_pos) {
                    self.damage_enemy(idx);
                    true
                } else {
                    false
                }
            }
            BulletOwner::Enemy(_) => {
                if let Some(player) = &self.player {
                    if player.pos == tile_pos {
                        if player.shield_ticks > 0 {
                            return true; // blocked by shield
                        }
                        self.kill_player();
                        return true;
                    }
                }
                false
            }
        }
    }

    /// Head-on player/enemy bullets destroy each other.
    pub(super) fn bullet_vs_bullet(&mut self) {
        let mut dead: Vec<usize> = Vec::new();
        let n = self.bullets.len();
        for i in 0..n {
            for j in i + 1..n {
                if dead.contains(&i) || dead.contains(&j) {
                    continue;
                }
                let clash = matches!(
                    (self.bullets[i].owner, self.bullets[j].owner),
                    (BulletOwner::Player, BulletOwner::Enemy(_))
                        | (BulletOwner::Enemy(_), BulletOwner::Player)
                );
                if !clash {
                    continue;
                }
                let (a, b) = (&self.bullets[i], &self.bullets[j]);
                let head_on = a.dir == b.dir.opposite();
                let hit = head_on
                    && ((a.qy == b.qy && (a.qx - b.qx).abs() <= a.speed + b.speed)
                        || (a.qx == b.qx && (a.qy - b.qy).abs() <= a.speed + b.speed));
                if hit {
                    dead.push(i);
                    dead.push(j);
                    self.effects.push(Effect {
                        pos: a.tile(),
                        ticks_left: speeds::EXPLOSION_TICKS / 2,
                        big: false,
                    });
                }
            }
        }
        dead.sort_unstable();
        dead.dedup();
        for i in dead.into_iter().rev() {
            self.bullets.remove(i);
        }
    }

    fn damage_enemy(&mut self, idx: usize) {
        let enemy = &mut self.enemies[idx];
        enemy.hp = enemy.hp.saturating_sub(1);
        if enemy.hp > 0 {
            return;
        }
        let enemy = self.enemies.remove(idx);
        self.score += enemy.kind.score();
        self.effects.push(Effect {
            pos: enemy.pos,
            ticks_left: speeds::EXPLOSION_TICKS,
            big: true,
        });
        if enemy.marked {
            self.drop_powerup(enemy.pos);
        }
    }

    fn kill_player(&mut self) {
        let Some(player) = self.player.take() else {
            return;
        };
        self.effects.push(Effect {
            pos: player.pos,
            ticks_left: speeds::EXPLOSION_TICKS,
            big: true,
        });
        self.lives = self.lives.saturating_sub(1);
        if self.lives == 0 {
            self.schedule_end(GameState::GameOver);
        } else {
            let spawn = self.map.player_spawns[0];
            self.player = Some(Player::new(spawn));
        }
    }

    fn destroy_base(&mut self) {
        if self.base_destroyed {
            return;
        }
        self.base_destroyed = true;
        let pos = self.map.base_pos;
        self.effects.push(Effect {
            pos,
            ticks_left: speeds::EXPLOSION_TICKS * 2,
            big: true,
        });
        self.schedule_end(GameState::GameOver);
    }

    fn schedule_end(&mut self, state: GameState) {
        if self.pending_end.is_none() {
            self.pending_end = Some((state, END_DELAY_TICKS));
        }
    }
}
