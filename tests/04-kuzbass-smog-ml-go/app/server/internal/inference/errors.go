package inference

import (
	"errors"
	"fmt"
)

var ErrUnknownCity = errors.New("неизвестный город")

type unknownModelErr string

func (e unknownModelErr) Error() string { return "неизвестная модель: " + string(e) }

func errUnknownModel(name string) error { return unknownModelErr(name) }

type badLenErr struct{ got, want int }

func (e *badLenErr) Error() string {
	return fmt.Sprintf("длина вектора признаков %d, ожидалось %d", e.got, e.want)
}

func errBadLen(got, want int) error { return &badLenErr{got, want} }

type ValidationError string

func (e ValidationError) Error() string { return string(e) }