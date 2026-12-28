// Launch the configured Python interpreter directly, never through a workspace shell.
package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
)

func run() error {
	if len(os.Args) != 2 || os.Args[1] != "--stdio" {
		return fmt.Errorf("usage: kronos-openidea --stdio")
	}
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	root := filepath.Dir(filepath.Dir(exe))
	python := os.Getenv("KRONOS_PYTHON")
	if python == "" {
		path, err := os.ReadFile(filepath.Join(root, "python.path"))
		if err != nil {
			return err
		}
		python = strings.TrimRight(string(path), "\r\n")
	}
	if !filepath.IsAbs(python) {
		return fmt.Errorf("invalid Python path, run setup.py again")
	}
	cmd := exec.Command(python, "-E", "-s", "-S", "-B", filepath.Join(root, "server", "main.py"), "--stdio")
	cmd.Dir = root
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	return cmd.Run()
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
