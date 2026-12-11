//! Enemy wave spawning and AI dispatch.

use super::Engine;
use crate::game::ai::{self, AiContext};
use crate::game::entities::{speeds, Bullet, BulletOwner, Enemy};
use crate::game::types::{Dir, Pos};

const MAX_ENEMIES_ON_FIELD: usize = 4;
const SPAWN_INTERVAL_TICKS: u32 = 60;

impl Engine {
    pub(super) fn update_enemies(&mut self) {
        if self.freeze_ticks > 0 {
            return;
        }
        let player_pos = self.player.as_ref().map(|p| p.pos);
        let occupied: Vec<Pos> = self
            .enemies
            .iter()
            .map(|e| e.pos)
            .chain(player_pos)
            .collect();
        let shots: Vec<(BulletOwner, Pos, Dir, i32)> = {
            let ctx = AiContext {
                map: &self.map,
                player: player_pos,
                occupied,
            };
            self.enemies
                .iter_mut()
                .filter_map(|e| {
                    if e.spawn_grace > 0 {
                        e.spawn_grace -= 1;
                        return None;
                    }
                    if ai::step(e, &ctx, &mut self.rng) {
                        let speed = if e.kind.fast_bullets() {
                            speeds::BULLET_SPEED_FAST
                        } else {
                            speeds::BULLET_SPEED
                        };
                        Some((BulletOwner::Enemy(e.id), e.pos, e.dir, speed))
                    } else {
                        None
                    }
                })
                .collect()
        };
        for (owner, pos, dir, speed) in shots {
            self.bullets
                .push(Bullet::new(owner, pos, dir, speed, false));
        }
    }

    pub(super) fn spawn_wave(&mut self) {
        if self.spawn_timer > 0 {
            self.spawn_timer -= 1;
            return;
        }
        if self.spawn_queue.is_empty() || self.enemies.len() >= MAX_ENEMIES_ON_FIELD {
            return;
        }
        let count = self.map.enemy_spawns.len();
        for k in 0..count {
            let idx = (self.spawn_rotation + k) % count;
            let sp = self.map.enemy_spawns[idx];
            let blocked =
                self.enemies.iter().any(|e| e.pos == sp) || self.player.iter().any(|p| p.pos == sp);
            if blocked {
                continue;
            }
            let kind = self.spawn_queue.remove(0);
            // Every third spawned enemy is a flashing bonus tank.
            let marked = self.spawned_total % 3 == 2;
            self.enemies
                .push(Enemy::new(self.next_enemy_id, kind, sp, marked));
            self.next_enemy_id += 1;
            self.spawned_total += 1;
            self.spawn_rotation = (idx + 1) % count;
            self.spawn_timer = SPAWN_INTERVAL_TICKS;
            return;
        }
    }
}
