from jurialmunkey.ftools import cached_property


class RatingsTraktMapperTrakt:
    name = 'trakt'

    def __init__(self, data):
        self.data = data

    def configure_rating(self, data):
        return int(float(data) * 10)

    @cached_property
    def rating(self):
        return self.get_rating('rating')

    def get_rating(self, key):
        try:
            data = self.data[key]
            return self.configure_rating(data)
        except (KeyError, TypeError, ValueError):
            return

    def configure_votes(self, data):
        return int(data)

    @cached_property
    def votes(self):
        try:
            data = self.data['votes']
            return self.configure_votes(data)
        except (KeyError, TypeError, ValueError):
            return

    def get_values(self):
        return (
            ('rating', self.rating),
            ('votes', self.votes),
        )

    @cached_property
    def outputs(self):
        return {f'{self.name}_{k}': v for k, v in self.get_values() if v}


class RatingsTraktMapperTMDb(RatingsTraktMapperTrakt):
    name = 'tmdb'


class RatingsTraktMapperIMDb(RatingsTraktMapperTrakt):
    name = 'imdb'


class RatingsTraktMapperMetacritic(RatingsTraktMapperTrakt):
    name = 'metacritic'

    def configure_rating(self, data):
        return int(data)  # Already a score out of 100


class RatingsTraktMapperRottenTomatoes(RatingsTraktMapperMetacritic):
    name = 'rottentomatoes'

    @cached_property
    def usermeter(self):
        return self.get_rating('user_rating')

    def get_values(self):
        return (
            ('rating', self.rating),
            ('image', self.rating and self.data.get('state')),
            ('usermeter', self.usermeter),
            ('usermeter_image', self.usermeter and self.data.get('user_state')),
        )


class RatingsTraktMapperLetterboxd(RatingsTraktMapperTrakt):
    name = 'letterboxd'

    def configure_rating(self, data):
        return int(float(data) * 20)


class RatingsTraktMapperMyAnimeList(RatingsTraktMapperTrakt):
    name = 'myanimelist'


def RatingsTraktMapper(name, data):
    routes = {
        'trakt': RatingsTraktMapperTrakt,
        'tmdb': RatingsTraktMapperTMDb,
        'imdb': RatingsTraktMapperIMDb,
        'metascore': RatingsTraktMapperMetacritic,
        'rotten_tomatoes': RatingsTraktMapperRottenTomatoes,
        'letterboxd': RatingsTraktMapperLetterboxd,
        'mal': RatingsTraktMapperMyAnimeList,
    }
    try:
        return routes[name](data)
    except KeyError:
        return


def map_trakt_ratings(meta):
    mappers = (i for i in (RatingsTraktMapper(name, data) for name, data in meta.items()) if i)
    return {k: v for i in mappers for k, v in i.outputs.items()}
