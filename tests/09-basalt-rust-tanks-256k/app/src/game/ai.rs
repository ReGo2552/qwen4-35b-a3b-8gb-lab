//! Deterministic enemy AI driven by the seeded [`Rng`].
//!
//! Enemies patrol, avoid dead ends, bias their movement toward the player or
//! the base, and shoot on cooldowns. Everything flows through the RNG, so the
//! same seed always produces the same battle.

use crate::game::entities::Enemy;
use crate::game::map::{GameMap, Tile};
use crate::game::rng::Rng;
use crate::game::types::{Dir, Pos};

/// Everything the AI needs to know about the world.
pub struct AiContext<'a> {
    pub map: &'a GameMap,
    /// Player position, if the player is alive.
    pub player: Option<Pos>,
    /// Tiles occupied by other tanks (including this enemy).
    pub occupied: Vec<Pos>,
}

impl AiContext<'_> {
    /// Can a tank stand on `pos`?
    fn walkable(&self, pos: Pos) -> bool {
        if !self.map.in_bounds(pos) {
            return false;
        }
        if self.map.tile(pos).blocks_tanks() {
            return false;
        }
        !self.occupied.contains(&pos)
    }
}

fn step_toward(from: Pos, to: Pos) -> Option<Dir> {
    let dx = to.x as i64 - from.x as i64;
    let dy = to.y as i64 - from.y as i64;
    if dx == 0 && dy == 0 {
        return None;
    }
    // Prefer the axis with the larger gap; fall back to the other axis.
    if dx.abs() >= dy.abs() && dx != 0 {
        Some(if dx > 0 { Dir::Right } else { Dir::Left })
    } else if dy != 0 {
        Some(if dy > 0 { Dir::Down } else { Dir::Up })
    } else {
        Some(if dx > 0 { Dir::Right } else { Dir::Left })
    }
}

/// Choose a movement direction for `enemy`: mostly toward a target, with
/// dead-end avoidance. Deterministic via `rng`.
fn choose_dir(enemy: &Enemy, ctx: &AiContext, rng: &mut Rng) -> Dir {
    let target = match (ctx.player, rng.chance(55)) {
        (Some(p), true) => Some(p),
        _ => Some(ctx.map.base_pos),
    };

    // Dead-end avoidance is handled by the walkable filter below; first try
    // a straight step toward the target.
    if let Some(target) = target {
        if let Some(dir) = step_toward(enemy.pos, target) {
            if let Some(next) = enemy.pos.offset(dir.delta().0, dir.delta().1) {
                if ctx.walkable(next) {
                    return dir;
                }
            }
        }
    }

    // Dead-end avoidance: collect walkable directions and pick one that is
    // not the direction we came from, when possible.
    let options: Vec<Dir> = Dir::ALL
        .iter()
        .copied()
        .filter(|d| {
            ctx.map
                .in_bounds(enemy.pos)
                .then(|| enemy.pos.offset(d.delta().0, d.delta().1))
                .flatten()
                .is_some_and(|n| ctx.walkable(n))
        })
        .collect();

    if options.is_empty() {
        return enemy.dir;
    }
    let forward: Vec<Dir> = options
        .iter()
        .copied()
        .filter(|d| *d != enemy.dir.opposite())
        .collect();
    let pool = if forward.is_empty() { options } else { forward };
    pool[rng.index(pool.len())]
}

/// Whether the enemy has a clear shot line to a point. Bullets fly over
/// water and bushes; brick, steel, and the base block the line.
fn clear_line(map: &GameMap, from: Pos, dir: Dir, to: Pos) -> bool {
    let (dx, dy) = dir.delta();
    let mut cur = from;
    loop {
        // Overshot the target without hitting it.
        if dx != 0 && ((dx > 0 && cur.x > to.x) || (dx < 0 && cur.x < to.x)) {
            return false;
        }
        if dy != 0 && ((dy > 0 && cur.y > to.y) || (dy < 0 && cur.y < to.y)) {
            return false;
        }
        cur = match cur.offset(dx, dy) {
            Some(c) => c,
            None => return false,
        };
        if cur == to {
            return true;
        }
        match map.tile(cur) {
            Tile::Brick(_) | Tile::Steel | Tile::Base => return false,
            _ => {}
        }
    }
}

/// Advance AI timers for one tick. Returns true when the enemy decides to
/// fire this tick (the engine then spawns the bullet).
pub fn step(enemy: &mut Enemy, ctx: &AiContext, rng: &mut Rng) -> bool {
    // Movement.
    if enemy.move_timer == 0 {
        let sliding = enemy.slide > 0;
        let dir = if sliding {
            enemy.dir
        } else {
            choose_dir(enemy, ctx, rng)
        };
        enemy.dir = dir;
        let next = enemy.pos.offset(dir.delta().0, dir.delta().1);
        match next {
            Some(next) if ctx.walkable(next) => {
                enemy.pos = next;
                // Ice gives 1-2 extra sliding steps in the same direction.
                if sliding {
                    enemy.slide -= 1;
                } else if ctx.map.tile(next).is_ice() {
                    enemy.slide = 1 + rng.below(2) as u8;
                }
            }
            _ => {
                enemy.slide = 0;
            }
        }
        enemy.move_timer = enemy.kind.move_ticks();
        if enemy.think_timer == 0 {
            enemy.think_timer = 20 + rng.below(40) as u32;
        }
    } else {
        enemy.move_timer -= 1;
    }

    if enemy.think_timer > 0 {
        enemy.think_timer -= 1;
    }

    // Shooting.
    if enemy.fire_cooldown > 0 {
        enemy.fire_cooldown -= 1;
    }
    if enemy.fire_cooldown > 0 || enemy.spawn_grace > 0 {
        return false;
    }

    let mut wants_fire = false;
    if let Some(player) = ctx.player {
        let aligned_x = player.x == enemy.pos.x;
        let aligned_y = player.y == enemy.pos.y;
        if aligned_x {
            let dir = if player.y < enemy.pos.y {
                Dir::Up
            } else {
                Dir::Down
            };
            if clear_line(ctx.map, enemy.pos, dir, player) {
                wants_fire = true;
            }
        } else if aligned_y {
            let dir = if player.x < enemy.pos.x {
                Dir::Left
            } else {
                Dir::Right
            };
            if clear_line(ctx.map, enemy.pos, dir, player) {
                wants_fire = true;
            }
        }
    }
    if !wants_fire {
        // Base pressure: shoot when roughly aligned with the base.
        let base = ctx.map.base_pos;
        let aligned = base.x == enemy.pos.x || base.y == enemy.pos.y;
        wants_fire = aligned && rng.chance(25);
    }
    if !wants_fire {
        wants_fire = rng.chance(10);
    }

    if wants_fire {
        enemy.fire_cooldown = 40 + rng.below(60) as u32;
        true
    } else {
        enemy.fire_cooldown = 5 + rng.below(10) as u32;
        false
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::map::GameMap;

    fn test_map() -> GameMap {
        GameMap::from_ascii(crate::game::map::stage_map(1).unwrap())
            .expect("stage 1 map must parse")
    }

    #[test]
    fn step_toward_picks_dominant_axis() {
        assert_eq!(
            step_toward(Pos::new(0, 0), Pos::new(5, 1)),
            Some(Dir::Right)
        );
        assert_eq!(step_toward(Pos::new(5, 5), Pos::new(5, 0)), Some(Dir::Up));
        assert_eq!(step_toward(Pos::new(2, 2), Pos::new(2, 2)), None);
    }

    #[test]
    fn ai_is_deterministic() {
        let map = test_map();
        let run = || {
            let mut rng = Rng::new(99);
            let mut e = Enemy::new(
                1,
                crate::game::entities::EnemyKind::Basic,
                Pos::new(12, 5),
                false,
            );
            let mut log = Vec::new();
            for _ in 0..300 {
                let ctx = AiContext {
                    map: &map,
                    player: Some(Pos::new(7, 25)),
                    occupied: vec![e.pos],
                };
                if step(&mut e, &ctx, &mut rng) {
                    log.push(e.pos);
                }
            }
            (e.pos, log.len())
        };
        assert_eq!(run(), run());
    }

    #[test]
    fn ai_does_not_walk_into_walls() {
        let map = test_map();
        let mut rng = Rng::new(5);
        let mut e = Enemy::new(
            1,
            crate::game::entities::EnemyKind::Fast,
            Pos::new(12, 1),
            false,
        );
        for _ in 0..500 {
            let ctx = AiContext {
                map: &map,
                player: None,
                occupied: vec![e.pos],
            };
            let _ = step(&mut e, &ctx, &mut rng);
            assert!(map.in_bounds(e.pos));
            assert!(!map.tile(e.pos).blocks_tanks());
        }
    }
}
