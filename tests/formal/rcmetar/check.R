# SPDX-License-Identifier: GPL-3.0-or-later

lean_fixtures <- function(formal_dir, lean) {
    old <- setwd(formal_dir)
    on.exit(setwd(old))
    tool_info <- system2(lean, "--version", stdout=TRUE, stderr=TRUE)
    pin <- sub("^.*:v", "", readLines("lean-toolchain", warn=FALSE))
    version <- grep("^Lean \\(version ", tool_info, value=TRUE)
    if (!is.null(attr(tool_info, "status")) || length(version) != 1L ||
        !startsWith(version, paste0("Lean (version ", pin, ","))) {
        stop("Expected Lean ", pin, ". Observed: ", paste(tool_info, collapse=" "), call.=FALSE)
    }
    output <- system2(lean, c("--run", "Statistics.lean"), stdout=TRUE, stderr=TRUE)
    if (!is.null(attr(output, "status"))) {
        stop("Lean rejected Statistics.lean:\n", paste(output, collapse="\n"), call.=FALSE)
    }
    cat(version, "\n")
    strsplit(output, "\t", fixed=TRUE)
}

rational_numbers <- function(fields) {
    vapply(strsplit(fields, "/", fixed=TRUE), function(parts) {
        n <- as.numeric(parts)
        stopifnot(length(n) %in% c(1L, 2L), all(is.finite(n)))
        if (length(n) == 1L) n else n[1L] / n[2L]
    }, numeric(1))
}

assert_close <- function(case, field, observed, expected) {
    if (!is.numeric(observed) || length(observed) != length(expected) ||
        any(!is.finite(observed)) ||
        any(abs(observed - expected) > 1e-11 * pmax(1, abs(expected)))) {
        stop(case, " ", field, " expected ", toString(expected),
             " but got ", toString(observed), call.=FALSE)
    }
}

check_tsa <- function(code, row) {
    vi <- rational_numbers(strsplit(row[2L], ",", fixed=TRUE)[[1L]])
    hr <- identical(row[3L], "true")
    random <- identical(row[4L], "true")
    policy <- row[5L]
    values <- rational_numbers(row[6:13])
    names(values) <- c("tau2", "i2", "variance", "delta", "d2", "factor", "base", "adjusted")
    delta <- values[["delta"]]
    prepared <- list(
        fit=list(vi=vi, tau2=values[["tau2"]], I2=100 * values[["i2"]]),
        axis=if (hr) "statistical-information" else "participants",
        variance=values[["variance"]], effect=if (hr) exp(delta) else delta,
        pc=.5, pe=.5 + delta, accrued=c(12, 24)
    )
    case <- paste0("TSA [", paste(row[2:9], collapse=" "), "]")
    for (alternative in c("two-sided", "greater")) {
        tail_alpha <- if (alternative == "two-sided") .025 else .05
        z_squared <- (stats::qnorm(tail_alpha, lower.tail=FALSE) + stats::qnorm(.8))^2
        settings <- list(
            metric=if (hr) "HR" else "RD",
            model=if (random) "random" else "fixed", heterogeneity=policy,
            alpha=.05, power=.8, alternative=alternative
        )
        actual <- code$.tsa.design(prepared, settings)
        assert_close(case, "diversity", actual$d2, values[["d2"]])
        assert_close(case, "adjustment", actual$adjustment, values[["factor"]])
        assert_close(case, "unadjusted", actual$ris.unadjusted, z_squared * values[["base"]])
        target <- z_squared * values[["adjusted"]]
        assert_close(case, "adjusted", actual$ris.adjusted, target)
        assert_close(case, "reported", actual$ris, if (hr) target else ceiling(target))
        settings$manual.ris <- 17.25
        assert_close(case, "manual", code$.tsa.design(prepared, settings)$ris, 17.25)
        if (!hr) {
            settings$manual.ris <- NULL
            settings$metric <- "MD"
            assert_close(case, "mean-difference", code$.tsa.design(prepared, settings)$ris.adjusted, target)
        }
    }
}

check_interval <- function(code, row) {
    values <- rational_numbers(row[2:7])
    input <- setNames(values[1:3], c("lower", "estimate", "upper"))
    result <- code$rcmetar.reitsma.fpr.interval.to.specificity(input)
    stopifnot(identical(names(result), names(input)))
    assert_close(paste0("Specificity interval [", toString(input), "]"), "values", result, values[4:6])
}

check_covariance <- function(code, row) {
    values <- rational_numbers(row[2:9])
    input <- matrix(values[1:4], nrow=2, byrow=TRUE)
    result <- code$rcmetar.reitsma.covariance.to.specificity(input)
    stopifnot(identical(dimnames(result), rep(list(c("sensitivity", "specificity")), 2L)))
    assert_close(paste0("Specificity covariance [", toString(values[1:4]), "]"),
                 "entries", as.numeric(t(result)), values[5:8])
}

load_rcmetar <- function(source_dir, mutation=NULL) {
    code <- new.env(parent=globalenv())
    paths <- file.path(source_dir, c("trial_sequential_analysis.R", "reitsma_methods.R"))
    for (path in paths) {
        if (!is.null(mutation) && basename(path) == mutation$file) {
            lines <- readLines(path, warn=FALSE)
            hit <- which(grepl(mutation$before, lines, fixed=TRUE))
            if (length(hit) != 1L) stop("Mutation anchor must match exactly one line: ", mutation$id)
            lines[hit] <- sub(mutation$before, mutation$after, lines[hit], fixed=TRUE)
            eval(parse(text=lines), envir=code)
        } else {
            sys.source(path, envir=code)
        }
    }
    code
}

check_conformance <- function(code, fixtures) {
    checks <- list(tsa=check_tsa, interval=check_interval, covariance=check_covariance)
    for (row in fixtures) checks[[row[1L]]](code, row)
    stopifnot(is.null(code$rcmetar.reitsma.fpr.interval.to.specificity(NULL)))
    stopifnot(is.null(code$rcmetar.reitsma.covariance.to.specificity(NULL)))
    one <- matrix(2)
    stopifnot(identical(code$rcmetar.reitsma.covariance.to.specificity(one), one))
}

check_mutations <- function(source_dir, fixtures) {
    mutate <- function(id, file, before, after, expected) {
        list(id=id, file=file, before=before, after=after, expected=expected)
    }
    tsa <- "trial_sequential_analysis.R"
    reitsma <- "reitsma_methods.R"
    mutations <- list(
        mutate("invert diversity subtraction", tsa, "1 - sum(1/(fit$vi+fit$tau2))/sum(1/fit$vi)", "sum(1/(fit$vi+fit$tau2))/sum(1/fit$vi) - 1", "^TSA .* diversity expected"),
        mutate("drop information-size inflation", tsa, "ris.unadjusted*adjustment", "ris.unadjusted", "^TSA .* adjusted expected"),
        mutate("use signed effect denominator", tsa, "4*z2*prepared$variance/delta^2", "4*z2*prepared$variance/delta", "^TSA .* unadjusted expected"),
        mutate("round participant size down", tsa, "else ceiling(ris.adjusted)", "else floor(ris.adjusted)", "^TSA .* reported expected"),
        mutate("round HR information up", tsa, "if (hr) ris.adjusted else ceiling", "if (hr) ceiling(ris.adjusted) else ceiling", "^TSA .* reported expected"),
        mutate("retain original interval endpoints", reitsma, 'c(lower=1 - fpr[["upper"]]', 'c(lower=1 - fpr[["lower"]]', "^Specificity interval .* values expected"),
        mutate("leave covariance signs unchanged", reitsma, "sign %*% covariance %*% sign", "covariance", "^Specificity covariance .* entries expected")
    )
    for (mutation in mutations) {
        code <- load_rcmetar(source_dir, mutation)
        failure <- tryCatch({
            check_conformance(code, fixtures)
            NULL
        }, error=function(error) conditionMessage(error))
        if (is.null(failure) || !grepl(mutation$expected, failure)) {
            stop("Mutation did not fail as expected: ", mutation$id, "\n", failure, call.=FALSE)
        }
        cat("Rejected mutation ", mutation$id, " — ", failure, "\n", sep="")
    }
}

args <- commandArgs(trailingOnly=TRUE)
if (length(args) > 1L || (length(args) == 1L && args != "--mutations")) {
    stop("Usage: Rscript --vanilla tests/formal/rcmetar/check.R [--mutations]", call.=FALSE)
}
formal_dir <- normalizePath("tests/formal/rcmetar", mustWork=TRUE)
source_dir <- normalizePath("r/RCMetaR/R", mustWork=TRUE)
lean <- Sys.getenv("RCMS_LEAN", "lean")
if (file.exists(lean)) {
    lean <- normalizePath(lean)
} else if (!nzchar(Sys.which(lean))) {
    stop("Lean executable unavailable. Put lean on PATH or set RCMS_LEAN.", call.=FALSE)
}
fixtures <- lean_fixtures(formal_dir, lean)
counts <- table(vapply(fixtures, `[`, character(1L), 1L))
stopifnot(identical(as.list(counts), list(covariance=27L, interval=35L, tsa=324L)))
cat("Lean proofs passed. Checking", paste(names(counts), counts, collapse=", "), "against R", as.character(getRversion()), "\n")
check_conformance(load_rcmetar(source_dir), fixtures)
if (length(args)) {
    check_mutations(source_dir, fixtures)
    check_conformance(load_rcmetar(source_dir), fixtures)
}
cat("RCMetaR statistical conformance passed.\n")
