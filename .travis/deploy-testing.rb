# frozen_string_literal: true

require 'open3'
require 'rbconfig'
require 'securerandom'

REGION = 'us-east-2'
APPLICATION = 'playnyu'
ENVIRONMENT = 'playnyu-test'
BUCKET = 'elasticbeanstalk-us-east-2-537751920541'
RETRY_SECONDS = 10
MAX_ATTEMPTS = 31

def skip_if_superseded(commit)
  remote, status = Open3.capture2('git', 'ls-remote', '--exit-code', 'origin', 'refs/heads/testing')
  abort 'Could not read the current testing branch tip.' unless status.success?

  return if remote.split.first == commit

  puts "Skipping deployment of #{commit} because testing has advanced."
  exit
end

def update_testing(client, label, commit)
  1.upto(MAX_ATTEMPTS) do |attempt|
    skip_if_superseded(commit)

    begin
      client.update_environment(environment_name: ENVIRONMENT, version_label: label)
      puts "Elastic Beanstalk accepted #{label} for deployment to #{ENVIRONMENT}."
      return
    rescue Aws::ElasticBeanstalk::Errors::InvalidParameterValue => error
      # Only retry the specific rejection caused by an environment update in progress.
      raise unless error.message.end_with?('Must be Ready.') && attempt < MAX_ATTEMPTS

      puts "Waiting for #{ENVIRONMENT} to become Ready (attempt #{attempt}/#{MAX_ATTEMPTS})."
      sleep RETRY_SECONDS
    end
  end
end

commit = ENV.fetch('TRAVIS_COMMIT')
skip_if_superseded(commit)

ENV['AWS_ACCESS_KEY_ID'] = ENV.fetch('AWS_ACCESS_KEY_ID_TESTING')
ENV['AWS_SECRET_ACCESS_KEY'] = ENV.fetch('AWS_SECRET_ACCESS_KEY_TESTING')
ENV.delete('ELASTIC_BEANSTALK_ACCESS_KEY_ID')
ENV.delete('ELASTIC_BEANSTALK_SECRET_ACCESS_KEY')
ENV.delete('ELASTIC_BEANSTALK_ENV')
label = "travis-#{commit}-#{ENV.fetch('TRAVIS_JOB_ID')}-#{SecureRandom.hex(4)}"

# Leaving --env unset keeps dpl's packaging, upload and version creation,
# without letting it issue the update_environment call.
published = system(
  RbConfig.ruby, '-S', 'dpl', 'elasticbeanstalk',
  '--region', REGION, '--app', APPLICATION, '--bucket', BUCKET, '--label', label
)
abort 'Could not publish the Elastic Beanstalk application version.' unless published

# dpl installs this SDK while publishing the version.
Gem.refresh
require 'aws-sdk-elasticbeanstalk'

credentials = Aws::Credentials.new(ENV.fetch('AWS_ACCESS_KEY_ID'), ENV.fetch('AWS_SECRET_ACCESS_KEY'))
client = Aws::ElasticBeanstalk::Client.new(region: REGION, credentials: credentials)
update_testing(client, label, commit)
