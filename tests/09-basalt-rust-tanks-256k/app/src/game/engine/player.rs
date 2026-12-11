//! Player tank updates: timers, shooting, turning, and sliding movement.

use super::Engine;
use crate::game::entities::{speeds, Bullet, BulletOwner};
use crate::game::types::{InputState, Pos};

impl Engine {
    pub(super) fn update_player(&mut self, input: &InputState) {
        if self.player.is_none() {
            return;
        }
        // Phase 1: timers and shooting.
        let mut shoot = false;
        let (bullet_speed, pierces, spawn_dir, spawn_pos) = {
            let Some(player) = self.player.as_mut() else {
                return;
            };
            player.age += 1;
            if player.shield_ticks > 0 {
                player.shield_ticks -= 1;
            }
            if player.shoot_timer > 0 {
                player.shoot_timer -= 1;
            }
            if input.fire && player.shoot_timer == 0 {
                let max = player.max_bullets();
                let in_flight = self
                    .bullets
                    .iter()
                    .filter(|b| b.owner == BulletOwner::Player)
                    .count();
                shoot = in_flight < max;
                if shoot {
                    player.shoot_timer = speeds::PLAYER_SHOOT_COOLDOWN;
                }
            }
            (
                player.bullet_speed(),
                player.pierces_steel(),
                player.dir,
                player.pos,
            )
        };
        if shoot {
            self.bullets.push(Bullet::new(
                BulletOwner::Player,
                spawn_pos,
                spawn_dir,
                bullet_speed,
                pierces,
            ));
        }

        // Phase 2: turning.
        if let Some(d) = input.dir {
            if let Some(p) = self.player.as_mut() {
                if d != p.dir {
                    p.dir = d;
                    p.move_timer = 0;
                }
            }
        }

        // Phase 3: movement, decided on snapshots to keep borrows clean.
        let (mpos, mdir, slide, mtimer) = match self.player.as_ref() {
            Some(p) => (p.pos, p.dir, p.slide, p.move_timer),
            None => return,
        };
        if mtimer > 0 {
            if let Some(p) = self.player.as_mut() {
                p.move_timer = mtimer - 1;
            }
            return;
        }
        let sliding = slide > 0;
        let dir = if sliding {
            mdir
        } else {
            match input.dir {
                Some(d) => d,
                None => return,
            }
        };
        let next = match mpos.offset(dir.delta().0, dir.delta().1) {
            Some(n) => n,
            None => {
                if let Some(p) = self.player.as_mut() {
                    p.slide = 0;
                }
                return;
            }
        };
        if self.tank_can_enter(next) {
            let ice = self.map.tile(next).is_ice();
            let new_slide = if sliding {
                slide - 1
            } else if ice {
                1 + self.rng.below(2) as u8
            } else {
                0
            };
            if let Some(p) = self.player.as_mut() {
                p.pos = next;
                p.dir = dir;
                p.slide = new_slide;
                p.move_timer = speeds::PLAYER_MOVE_TICKS;
            }
        } else if let Some(p) = self.player.as_mut() {
            p.slide = 0;
            p.move_timer = 2;
        }
    }

    pub(super) fn tank_can_enter(&self, pos: Pos) -> bool {
        if !self.map.in_bounds(pos) || self.map.tile(pos).blocks_tanks() {
            return false;
        }
        if let Some(p) = &self.player {
            if p.pos == pos {
                return false;
            }
        }
        !self.enemies.iter().any(|e| e.pos == pos)
    }
}
