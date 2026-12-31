// v2: v1をGoに書き換えた版。切り戻しを体験するため、わざと不具合を1つ残している。
package main

import (
	"context"
	"errors"
	"fmt"
	"strings"

	"github.com/aws/aws-lambda-go/lambda"
	"github.com/aws/aws-lambda-go/lambdacontext"
)

const maxNameLength = 10

type request struct {
	Name string `json:"name"`
}

type response struct {
	Message       string `json:"message"`
	Release       string `json:"release"`
	LambdaVersion string `json:"lambda_version"`
}

func handle(_ context.Context, req request) (response, error) {
	name := strings.TrimSpace(req.Name)
	if name == "" {
		return response{}, errors.New("name は必須")
	}

	// 【わざと残した不具合】Goのlen()は文字数ではなくバイト数を返す。
	// ひらがなや漢字は1文字3バイトなので、4文字以上の日本語名が弾かれる。
	// 正しくは utf8.RuneCountInString(name) で数える。
	if len(name) > maxNameLength {
		return response{}, fmt.Errorf("name は%d文字以内", maxNameLength)
	}

	return response{
		Message:       fmt.Sprintf("こんにちは、%sさん", name),
		Release:       "v2 (Go)",
		LambdaVersion: lambdacontext.FunctionVersion,
	}, nil
}

func main() {
	lambda.Start(handle)
}
