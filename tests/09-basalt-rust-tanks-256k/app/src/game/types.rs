//! Core shared types: coordinates, directions, input, game states.

/// Tile position on the map grid.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Pos {
    pub x: u32,
    pub y: u32,
}

impl Pos {
    pub fn new(x: u32, y: u32) -> Self {
        Self { x, y }
    }

    pub fn offset(self, dx: i32, dy: i32) -> Option<Pos> {
        let x = i64::from(self.x) + i64::from(dx);
        let y = i64::from(self.y) + i64::from(dy);
        if x < 0 || y < 0 || x > u32::MAX as i64 || y > u32::MAX as i64 {
            return None;
        }
        Some(Pos::new(x as u32, y as u32))
    }
}

/// Axis-aligned direction.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Dir {
    Up,
    Down,
    Left,
    Right,
}

impl Dir {
    /// Tile offset for one step in this direction.
    pub fn delta(self) -> (i32, i32) {
        match self {
            Dir::Up => (0, -1),
            Dir::Down => (0, 1),
            Dir::Left => (-1, 0),
            Dir::Right => (1, 0),
        }
    }

    /// Opposite direction.
    pub fn opposite(self) -> Dir {
        match self {
            Dir::Up => Dir::Down,
            Dir::Down => Dir::Up,
            Dir::Left => Dir::Right,
            Dir::Right => Dir::Left,
        }
    }

    /// All four directions in a stable order (useful for deterministic iteration).
    pub const ALL: [Dir; 4] = [Dir::Up, Dir::Right, Dir::Down, Dir::Left];

    /// Horizontal axis direction, if this direction is horizontal.
    pub fn is_horizontal(self) -> bool {
        matches!(self, Dir::Left | Dir::Right)
    }
}

/// One simulation frame of player intent, produced by the UI/input layer.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct InputState {
    /// Currently held movement direction (None when nothing is held).
    pub dir: Option<Dir>,
    /// Fire was requested this frame (edge-triggered).
    pub fire: bool,
    /// Pause toggle requested (edge-triggered).
    pub pause: bool,
    /// Restart requested (edge-triggered).
    pub restart: bool,
    /// Quit requested (edge-triggered).
    pub quit: bool,
}

impl InputState {
    pub fn none() -> Self {
        Self::default()
    }
}

/// High-level game state machine.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum GameState {
    Title,
    Playing,
    Paused,
    StageClear,
    GameOver,
    Victory,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dir_deltas_and_opposites() {
        assert_eq!(Dir::Up.delta(), (0, -1));
        assert_eq!(Dir::Down.delta(), (0, 1));
        assert_eq!(Dir::Left.delta(), (-1, 0));
        assert_eq!(Dir::Right.delta(), (1, 0));
        for d in Dir::ALL {
            assert_eq!(d.opposite().opposite(), d);
        }
    }

    #[test]
    fn pos_offset_bounds() {
        assert_eq!(Pos::new(0, 0).offset(-1, 0), None);
        assert_eq!(Pos::new(0, 0).offset(0, -1), None);
        assert_eq!(Pos::new(5, 5).offset(1, 1), Some(Pos::new(6, 6)));
    }
}
