package main

import (
	"context"
	"testing"
)

// 英字の名前しか試していないため、日本語名の不具合を見逃す。
// 「テストもデプロイも成功したが、動かしたら不具合があった」を再現するため、わざとこうしている。
func TestHandle(t *testing.T) {
	got, err := handle(context.Background(), request{Name: "haze"})
	if err != nil {
		t.Fatal(err)
	}
	if want := "こんにちは、hazeさん"; got.Message != want {
		t.Errorf("message = %q, want %q", got.Message, want)
	}
}

func TestHandleRejectsInvalidName(t *testing.T) {
	for _, name := range []string{"", "  ", "abcdefghijk"} {
		if _, err := handle(context.Background(), request{Name: name}); err == nil {
			t.Errorf("name %q: エラーになるはず", name)
		}
	}
}
