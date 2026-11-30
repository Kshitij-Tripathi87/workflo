package cli

import "strings"

// unifiedPreview renders a small line-oriented diff of old against new.
//
// Config files are tens of lines, so the simple LCS table is deliberately
// kept: no dependency, deterministic output, and enough context for a user to
// see exactly what --force is about to change.
func unifiedPreview(oldContent, newContent, oldName, newName string) string {
	oldLines := splitLines(oldContent)
	newLines := splitLines(newContent)
	var b strings.Builder
	b.WriteString("--- " + oldName + "\n")
	b.WriteString("+++ " + newName + "\n")

	// lcs[i][j] = length of the longest common subsequence of suffixes.
	lcs := make([][]int, len(oldLines)+1)
	for i := range lcs {
		lcs[i] = make([]int, len(newLines)+1)
	}
	for i := len(oldLines) - 1; i >= 0; i-- {
		for j := len(newLines) - 1; j >= 0; j-- {
			if oldLines[i] == newLines[j] {
				lcs[i][j] = lcs[i+1][j+1] + 1
			} else if lcs[i+1][j] >= lcs[i][j+1] {
				lcs[i][j] = lcs[i+1][j]
			} else {
				lcs[i][j] = lcs[i][j+1]
			}
		}
	}

	i, j := 0, 0
	for i < len(oldLines) && j < len(newLines) {
		switch {
		case oldLines[i] == newLines[j]:
			b.WriteString("  " + oldLines[i] + "\n")
			i++
			j++
		case lcs[i+1][j] >= lcs[i][j+1]:
			b.WriteString("- " + oldLines[i] + "\n")
			i++
		default:
			b.WriteString("+ " + newLines[j] + "\n")
			j++
		}
	}
	for ; i < len(oldLines); i++ {
		b.WriteString("- " + oldLines[i] + "\n")
	}
	for ; j < len(newLines); j++ {
		b.WriteString("+ " + newLines[j] + "\n")
	}
	return b.String()
}

func splitLines(content string) []string {
	text := strings.TrimSuffix(content, "\n")
	if text == "" {
		return nil
	}
	return strings.Split(text, "\n")
}
