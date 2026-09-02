class RepoInvestigatorError(RuntimeError):
    """Base error with a user-safe message."""


class RepositoryError(RepoInvestigatorError):
    pass


class DependencyUnavailable(RepoInvestigatorError):
    pass


class IndexUnavailable(RepoInvestigatorError):
    pass
